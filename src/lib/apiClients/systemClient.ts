import { request } from "../apiRequest";
import type { HardwareProfile, HealthResponse } from "../apiTypes";

export const systemClient = {
  health: () =>
    request<HealthResponse>("/api/health"),
  getHardware: () =>
    request<HardwareProfile>("/api/hardware"),
};
