# Third-party notices

Walkframe's [MIT license](LICENSE) covers its own code and documentation.
Dependencies, model weights, input footage and assets retain their own terms.

## Offline HTML files

A tour contains a copy of the viewer, including the following components.
Keep the notices embedded in the HTML when sharing or repackaging it.
The private export uses the same viewer.

| Component | Terms and source |
| --- | --- |
| Walkframe viewer and preview | [MIT](LICENSE). The standalone progress page also carries this notice. |
| Three.js r160 and its addons | [MIT](https://github.com/mrdoob/three.js/blob/r160/LICENSE). The build reads the notice from the installed package. |
| Lookup tables for rectangular lights | [Three.js source](https://github.com/mrdoob/three.js/blob/r160/examples/jsm/lights/RectAreaLightUniformsLib.js#L24-L33) and [upstream LTC license](https://github.com/selfshadow/ltc_code/blob/master/LICENSE). The [local copy](viewer/LTC-LICENSE.txt) includes the copyright, citation, redistribution terms and disclaimer. |

The rectangular lights use the work of Eric Heitz, Jonathan Dupuy, Stephen Hill
and David Neubelt, [Real-Time Polygonal-Light Shading with Linearly Transformed
Cosines](https://eheitzresearch.wordpress.com/415-2/), ACM Transactions on
Graphics 35(4), 2016.

## Tools installed separately

These tools run on the build machine. The repository and the generated HTML
do not include their executables or Python packages. If you redistribute an
environment, container or binary, check the exact packages and their bundled
libraries as well.

| Tool | Upstream terms |
| --- | --- |
| [esbuild](https://github.com/evanw/esbuild/blob/main/LICENSE.md) | MIT |
| [NumPy](https://numpy.org/doc/stable/license.html), [SciPy](https://github.com/scipy/scipy/blob/main/LICENSE.txt) | BSD-3-Clause for the core projects, with additional component notices |
| [OpenCV Python wheels](https://github.com/opencv/opencv-python#licensing) | Apache-2.0 for OpenCV, MIT for the packaging scripts. See the wheel's third-party notices for bundled codecs and libraries. |
| [COLMAP and PyCOLMAP](https://colmap.github.io/license.html) | BSD-3-Clause, with independently licensed dependencies |
| [Playwright for Python](https://github.com/microsoft/playwright-python/blob/main/LICENSE) | Apache-2.0. Browsers have their own terms. |
| [FFmpeg](https://ffmpeg.org/legal.html) | Optional external command for camera playback. The base license is LGPL-2.1-or-later. Builds with GPL components such as libx264 are subject to GPL terms. |

## Optional diffuse lighting

The optional baker uses a separately installed [Blender Python module](https://pypi.org/project/bpy/). Blender is distributed under the GNU GPL. Walkframe runs the helper in a separate interpreter. No Blender binaries are included in the repository or exported viewer.

## Optional video analysis

The [video evidence helper](scripts/video_evidence.py) expects a separate
[PyTorch](https://github.com/pytorch/pytorch/blob/main/LICENSE) environment,
local model code and user-supplied weights. No checkpoints ship with Walkframe.

- [SAM 2.1 Hiera Tiny](https://github.com/facebookresearch/sam2#license) uses
  Apache-2.0 for its checkpoint. The upstream project also has a
  [separate notice for cctorch](https://github.com/facebookresearch/sam2/blob/main/LICENSE_cctorch).
- The helper selects [Video Depth Anything Small](https://github.com/DepthAnything/Video-Depth-Anything#license)
  for relative depth. The Small checkpoint is Apache-2.0. The Base and Large
  checkpoints have different terms, [CC BY-NC 4.0](https://creativecommons.org/licenses/by-nc/4.0/),
  which restrict commercial use.

Check the license for the exact checkpoint if you change models.
