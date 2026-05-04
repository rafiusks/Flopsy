import { BASE_URL, request } from "../apiRequest";
import type { DeleteGalleryEntryResponse, GalleryEntry } from "../apiTypes";

export const galleryClient = {
  getGallery: () =>
    request<GalleryEntry[]>("/api/gallery"),
  getGalleryImageUrl: (id: string) =>
    `${BASE_URL}/api/gallery/${encodeURIComponent(id)}/image`,
  deleteGalleryEntry: (id: string) =>
    request<DeleteGalleryEntryResponse>(`/api/gallery/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
};
