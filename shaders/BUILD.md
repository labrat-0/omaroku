# Shader build provenance

`shaders/aurora.frag.qsb` is compiled from `shaders/aurora.frag` in this repository, nothing else.

- Tool: Qt Shader Baker `qsb` **6.12.1** (Arch package `qt6-shadertools 6.12.1-1`, the version
  Omarchy ships), at `/usr/lib/qt6/bin/qsb`.
- Command, run from the repository root:

  ```bash
  /usr/lib/qt6/bin/qsb --glsl "100es,120,150" --hlsl 50 --msl 12 -o shaders/aurora.frag.qsb shaders/aurora.frag
  ```

- Check: `tools/check-shader.sh` rebuilds it into a temporary file and compares it byte for byte
  with the committed one. With qsb 6.12.1 the rebuild is identical.

## Origin and license

The shader is an original port, by the plugin's author, of the dot-field background of
[mickdonahue.io](https://mickdonahue.io), the author's own site (`js/fx.js`, also the author's
work). No third-party code or assets are included. It is released with the rest of this
repository under the MIT license in `LICENSE`.
