import { request } from "../apiRequest";
import type {
  EnhanceResult,
  FaceModelInfo,
  FaceRestoreResult,
  UpscaleResult,
  UpscalerModelInfo,
} from "../apiTypes";

export const postprocessClient = {
  upscaleImage: (galleryId: string, scale = 4, model = "realesrgan-x4plus") =>
    request<UpscaleResult>("/api/upscale", {
      method: "POST",
      body: JSON.stringify({ gallery_id: galleryId, scale, model }),
    }),
  getUpscalerModels: () =>
    request<{ models: UpscalerModelInfo[] }>("/api/upscale/models"),
  downloadUpscalerModel: (model = "realesrgan-x4plus") =>
    request<{ status: string; model: string }>("/api/upscale/download", {
      method: "POST",
      body: JSON.stringify({ model }),
    }),
  restoreFaces: (
    galleryId: string,
    model = "gfpgan-v1.4",
    onlyCenterFace = false,
    weight = 0.5,
  ) =>
    request<FaceRestoreResult>("/api/face-restore", {
      method: "POST",
      body: JSON.stringify({
        gallery_id: galleryId,
        model,
        only_center_face: onlyCenterFace,
        weight,
      }),
    }),
  getFaceModels: () =>
    request<{ models: FaceModelInfo[] }>("/api/face-restore/models"),
  downloadFaceModel: (model = "gfpgan-v1.4") =>
    request<{ status: string; model: string }>("/api/face-restore/download", {
      method: "POST",
      body: JSON.stringify({ model }),
    }),
  enhanceImage: (
    galleryId: string,
    scale = 4,
    options: {
      upscalerModel?: string;
      faceModel?: string;
      faceWeight?: number;
      onlyCenterFace?: boolean;
      skipFaceRestore?: boolean;
      skipUpscale?: boolean;
    } = {},
  ) =>
    request<EnhanceResult>("/api/enhance", {
      method: "POST",
      body: JSON.stringify({
        gallery_id: galleryId,
        scale,
        upscaler_model: options.upscalerModel ?? "realesrgan-x4plus",
        face_model: options.faceModel ?? "gfpgan-v1.4",
        face_weight: options.faceWeight ?? 0.5,
        only_center_face: options.onlyCenterFace ?? false,
        skip_face_restore: options.skipFaceRestore ?? false,
        skip_upscale: options.skipUpscale ?? false,
      }),
    }),
};
