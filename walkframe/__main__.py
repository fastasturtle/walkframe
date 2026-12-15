"""Run from the checkout with python -m walkframe RUN COMMAND."""

import argparse
from pathlib import Path

from .preview import finish, post, start, status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="e.g. runs/kitchen")
    sub = parser.add_subparsers(dest="action", required=True)
    live = sub.add_parser("preview", help="Start a local preview or finish a replay")
    live.add_argument("--title", help="Short display name")
    live.add_argument(
        "--out",
        type=Path,
        help="Local HTML page. With --finish this is a portable replay.",
    )
    live.add_argument("--finish", action="store_true")
    send = sub.add_parser("post", help="Append an image to the current preview")
    send.add_argument("image", type=Path)
    send.add_argument("caption")
    send.add_argument("--stage", default="Review")
    send.add_argument("--detail", default="")
    note = sub.add_parser(
        "status", help="Update the preview during a longer calculation"
    )
    note.add_argument("text")
    visual = sub.add_parser(
        "illustrate", help="Post a local construction view to the preview"
    )
    visual.add_argument(
        "kind", choices=["plan", "edges", "wireframe", "depth", "normals", "layers"]
    )
    visual.add_argument("--frame", help="Optional fitting frame basename")
    clip = sub.add_parser("extract")
    clip.add_argument("paths", nargs="*", type=Path)
    clip.add_argument("--fps", type=float, default=8)
    clip.add_argument(
        "--limit", type=int, default=360, help="max sampled frames per clip"
    )
    sfm = sub.add_parser("solve")
    sfm.add_argument(
        "--focal",
        type=float,
        default=0.65,
        help="initial focal length / longer image dimension",
    )
    sfm.add_argument("--peak", type=float, default=0.0045)
    sfm.add_argument("--threads", type=int, default=6)
    align = sub.add_parser("align")
    align.add_argument("--component", type=int, required=True)
    align.add_argument("--scale", type=float, default=1.0)
    align.add_argument("--yaw", type=float, default=0, help="degrees")
    align.add_argument("--up", nargs=3, type=float)
    align.add_argument("--origin", nargs=3, type=float)
    sub.add_parser("survey")
    sub.add_parser("fit")
    bake_cmd = sub.add_parser("bake")
    bake_cmd.add_argument(
        "--refine", action="store_true",
        help="Fuse subpixel detail and correct local RGB on accepted panel maps",
    )
    path = sub.add_parser(
        "flight", help="Prepare synchronized video playback before a build"
    )
    path.add_argument(
        "paths", type=Path, nargs="+", help="Original clips in extraction order"
    )
    pairs = sub.add_parser("frameset", help="Export calibrated pairs for visual review")
    pairs.add_argument(
        "--effects",
        action="store_true",
        help="Include supported ambient occlusion and authored area lights",
    )
    pairs.add_argument("--per-clip", type=int, default=10)
    pairs.add_argument("--split", choices=["fit", "check"], default="fit")
    path.add_argument(
        "--no-refine",
        action="store_true",
        help="Interpolate between registered anchors only",
    )
    sub.add_parser(
        "parallax", help="Report inconsistent motion on mapped panels after bake"
    )
    light = sub.add_parser(
        "relight", help="Fit light RGB gains or bake Cycles lighting"
    )
    light.add_argument("--cycles-python", help="Python executable with bpy and numpy")
    light.add_argument(
        "--local", action="store_true", help="fit smooth residual gains after Cycles"
    )
    light.add_argument("--samples", type=int, default=16)
    light.add_argument(
        "--views", type=int, default=12, help="fit frames per clip, 0 to bake only"
    )
    kit = sub.add_parser("build")
    kit.add_argument(
        "--private",
        action="store_true",
        help="omit photos, point cloud and source cameras",
    )
    kit.add_argument("--html-only", action="store_true")
    check = sub.add_parser("probe")
    check.add_argument(
        "--limit",
        type=float,
        required=True,
        help="max search distance per axis in scene units",
    )
    plane = sub.add_parser("sweep")
    plane.add_argument("panel")
    plane.add_argument("--span", required=True, type=float)
    visual = sub.add_parser("review")
    visual.add_argument(
        "--fit-views",
        type=int,
        default=12,
        help="extra fitting frames across the capture",
    )
    contest = sub.add_parser("compete")
    contest.add_argument("group")
    contest.add_argument("passes", type=int, nargs="+")
    contest.add_argument("--checks", action="store_true")
    args = parser.parse_args()
    run = args.run
    if args.action == "preview":
        if args.finish:
            finish(run, args.out)
        else:
            start(run, args.title, args.out)
    elif args.action == "post":
        post(run, args.image, args.caption, args.stage, args.detail)
    elif args.action == "status":
        status(run, args.text)
    else:
        reconstruct(args)


def reconstruct(args):
    # A user can open the live page before the reconstruction environment exists.
    from .baking import bake, review
    from .cameras import export, extract, read, solve, write
    from .competition import compare
    from .flight import encode, frameset
    from .geometry import fit_landmarks
    from .probe import probe
    from .publish import build
    from .sweep import sweep

    run = args.run
    if args.action == "illustrate":
        from .visuals import illustrate

        illustrate(run, args.kind, args.frame)
    elif args.action == "extract":
        paths = args.paths or sorted(
            p
            for p in Path("input").glob("*")
            if p.suffix.lower() in {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
        )
        extract(run, paths, args.fps, args.limit)
    elif args.action == "solve":
        solve(run, args.focal, args.peak, args.threads)
    elif args.action == "align":
        export(run, args.component, args.scale, args.yaw, args.up, args.origin)
    elif args.action == "survey":
        build(run, survey=True)
    elif args.action == "fit":
        write(
            run / "landmarks.json",
            fit_landmarks(read(run / "cameras.json"), read(run / "marks.json")),
        )
        print(run / "landmarks.json")
    elif args.action == "bake":
        bake(run, refine=args.refine)
    elif args.action == "flight":
        encode(run, args.paths, not args.no_refine)
    elif args.action == "parallax":
        from .tracking import panel_report

        panel_report(run)
    elif args.action == "frameset":
        frameset(run, args.per_clip, args.split, args.effects)
    elif args.action == "relight":
        from .relight import relight

        relight(run, args.cycles_python, args.samples, args.views, local=args.local)
    elif args.action == "build":
        build(run, private=args.private, html_only=args.html_only)
    elif args.action == "probe":
        probe(run, args.limit)
    elif args.action == "sweep":
        sweep(run, args.panel, args.span)
    elif args.action == "compete":
        compare(run, args.group, args.passes, args.checks)
    elif args.action == "review":
        review(run, args.fit_views)


if __name__ == "__main__":
    main()
