// PARCHE LOCAL - HDR output (2026-11-29), see hdr_output in d3d12_presenter.cpp.
//
// The game's picture is SDR (display-referred, gamma 2.2). In HDR mode the
// presenter draws it and the UI into two SDR textures, and this pass writes
// them to an scRGB swap chain (R16G16B16A16_FLOAT, linear BT.709, 1.0 = 80
// nits):
// - the picture linear, SDR white at the paper white, and the highlights
//   (by luminance, so the hue stays) stretched smoothly up to the peak;
// - the UI over it at the paper white, never stretched.
//
// Compiled with the Windows SDK's fxc into bytecode/d3d12_5_1:
//   fxc /nologo /T vs_5_1 /E VSMain /Vn hdr_output_vs /Fh hdr_output_vs.h hdr_output.hlsl
//   fxc /nologo /T ps_5_1 /E PSMain /Vn hdr_output_ps /Fh hdr_output_ps.h hdr_output.hlsl

Texture2D<float4> xe_hdr_scene : register(t0);
Texture2D<float4> xe_hdr_ui : register(t1);

cbuffer xe_hdr_constants : register(b0) {
  // scRGB units (nits / 80).
  float xe_hdr_paper_white;  // SDR white of the picture
  float xe_hdr_peak;         // the brightest highlight
  float xe_hdr_ui_white;     // white of the UI
  // How close to white the stretch starts: luminance^exponent.
  float xe_hdr_exponent;
};

void VSMain(uint vertex_id : SV_VertexID, out float4 position : SV_Position) {
  // One triangle covering the target.
  float2 uv = float2((vertex_id << 1) & 2, vertex_id & 2);
  position = float4(uv * float2(2.0, -2.0) + float2(-1.0, 1.0), 0.0, 1.0);
}

float3 ToLinear(float3 color) { return pow(saturate(color), 2.2); }

float4 PSMain(float4 position : SV_Position) : SV_Target {
  int3 pixel = int3(int2(position.xy), 0);
  float3 scene = ToLinear(xe_hdr_scene.Load(pixel).rgb);
  // Luminance (BT.709): white and bright, desaturated highlights reach the
  // peak, saturated colours stay near the paper white.
  float luminance = dot(scene, float3(0.2126, 0.7152, 0.0722));
  float stretched = xe_hdr_paper_white * luminance +
                    max(xe_hdr_peak - xe_hdr_paper_white, 0.0) *
                        pow(saturate(luminance), xe_hdr_exponent);
  float3 color = luminance > 0.0 ? scene * (stretched / luminance) : float3(0.0, 0.0, 0.0);
  // The UI was drawn over transparent black: premultiplied colour, coverage
  // in alpha.
  float4 ui = xe_hdr_ui.Load(pixel);
  if (ui.a > 0.0) {
    float3 ui_linear = ToLinear(ui.rgb / ui.a) * xe_hdr_ui_white;
    color = color * (1.0 - ui.a) + ui_linear * ui.a;
  }
  return float4(color, 1.0);
}
