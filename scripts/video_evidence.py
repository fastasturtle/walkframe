"""Generate SAM 2 masks and relative inverse depth from a local RGB sequence."""

import argparse
import json
from pathlib import Path

import cv2 as cv
import numpy as np


def segment(directory, prompts, weights, device):
    from sam2.build_sam import build_sam2_video_predictor

    if not prompts["objects"] or not 0 <= prompts["frame"] < len(
        list(directory.glob("*.jpg"))
    ):
        raise ValueError("Expected object prompts on a frame in this sequence")
    tracker = build_sam2_video_predictor(
        "configs/sam2.1/sam2.1_hiera_t.yaml",
        str(weights),
        device=device,
        apply_postprocessing=False,
    )
    state = tracker.init_state(video_path=str(directory), offload_video_to_cpu=True)
    seed = prompts["frame"]
    mask = np.zeros(
        (
            state["num_frames"],
            len(prompts["objects"]),
            state["video_height"],
            state["video_width"],
        ),
        dtype=bool,
    )
    for i, obj in enumerate(prompts["objects"]):
        pos, neg = obj.get("positive", []), obj.get("negative", [])
        clicks = {}
        if pos or neg:
            clicks["points"] = np.asarray(pos + neg, np.float32)
            clicks["labels"] = np.asarray([1] * len(pos) + [0] * len(neg), np.int32)
        tracker.add_new_points_or_box(
            inference_state=state,
            frame_idx=seed,
            obj_id=i,
            box=np.asarray(obj["box"], np.float32),
            **clicks,
        )
    for backwards in (False, True):
        for frame, ids, logits in tracker.propagate_in_video(
            state, start_frame_idx=seed, reverse=backwards
        ):
            mask[frame, ids] = (logits[:, 0] > 0).cpu().numpy()
    return mask


def relative_depth(files, weights, device, size):
    import torch
    from video_depth_anything.video_depth import VideoDepthAnything

    net = VideoDepthAnything(
        encoder="vits", features=64, out_channels=[48, 96, 192, 384]
    )
    net.load_state_dict(torch.load(weights, map_location="cpu", weights_only=True))
    net.to(device).eval()
    frames = np.stack(
        [cv.cvtColor(cv.imread(str(file)), cv.COLOR_BGR2RGB) for file in files]
    )
    depth, _ = net.infer_video_depth(
        frames, target_fps=-1, input_size=size, device=device, fp32=True
    )
    if not np.isfinite(depth).all() or depth.max() <= depth.min():
        raise ValueError("Invalid Video Depth Anything predictions")
    return depth


def align(root):
    from walkframe.video_evidence import calibrate, depth_samples

    views = json.loads((root / "views.json").read_text())
    relative = np.load(root / "relative.npy", mmap_mode="r")
    with np.load(root / "masks.npz") as archive:
        masks = archive["masks"]
    if len(views) != len(relative) or len(views) != len(masks):
        raise ValueError("Expected a matching mask set and prediction per camera")
    output = []
    with np.load(root / "tracks.npz") as tracks:
        for v, depth, mask in zip(views, relative, masks, strict=True):
            rows = tracks.get(v["name"])
            if rows is None:
                output.append(None)
                continue
            samples = depth_samples(v, rows, depth, mask)
            try:
                output.append(calibrate(samples))
            except ValueError as exc:
                print(v["name"], "using masks only", exc)
                output.append(None)
    (root / "calib.json").write_text(json.dumps(output, indent=2))
    valid = [r["median_rel"] for r in output if r is not None]
    print(
        f"Calibrated {len(valid)}/{len(output)} frames. Median control error",
        np.median(valid) if valid else "unavailable",
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("model", choices=["sam", "depth", "align"])
    parser.add_argument("weights", type=Path, nargs="?")
    parser.add_argument("--device", choices=["cpu", "cuda", "mps"])
    parser.add_argument(
        "--size", type=int, default=294, help="Short edge for Video Depth Anything"
    )
    args = parser.parse_args()
    if args.model == "align":
        if args.weights:
            parser.error("align takes no model weights")
        align(args.run)
        return
    if not args.weights or not args.weights.is_file():
        parser.error("Provide the local checkpoint path")
    if args.size <= 0:
        parser.error("Depth input size must be positive")
    import torch

    device = args.device or (
        "cuda"
        if torch.cuda.is_available()
        else "mps"
        if torch.backends.mps.is_available()
        else "cpu"
    )
    root = args.run
    files = sorted((root / "frames").glob("*.jpg"))
    if not files or [p.name for p in files] != [
        f"{i:05}.jpg" for i in range(len(files))
    ]:
        parser.error("Expected frames/00000.jpg, frames/00001.jpg, ... in sequence")
    print(args.model, torch.__version__, device, len(files), "frames", flush=True)
    with torch.inference_mode():
        if args.model == "sam":
            prompts = json.loads((root / "prompts.json").read_text())
            masks = segment(root / "frames", prompts, args.weights, device)
            np.savez_compressed(
                root / "masks.npz",
                masks=masks,
                names=[obj["name"] for obj in prompts["objects"]],
            )
            print(masks.sum(axis=(2, 3)))
        else:
            depth = relative_depth(files, args.weights, device, args.size)
            np.save(root / "relative.npy", depth)
            print(depth.shape, depth.min(), depth.max())


if __name__ == "__main__":
    main()
