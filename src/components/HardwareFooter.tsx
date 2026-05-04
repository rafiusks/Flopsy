/**
 * HardwareFooter — always-visible bottom status bar.
 *
 * Left group: connection + GPU + accelerator.
 * Right group: memory + available backends.
 * Right group hidden at <1000px.
 */

import type { HardwareProfile } from "../lib/apiTypes";
import { formatMB, acceleratorLabel, acceleratorColor } from "../lib/formatting";

interface Props {
  hardware: HardwareProfile | null;
  backendConnected: boolean;
}

function Separator() {
  return <span className="hw-footer__separator" aria-hidden="true">|</span>;
}

function backendDisplayName(backend: string): string {
  const names: Record<string, string> = {
    mlx: "MLX",
    coreml: "Core ML",
    diffusers: "Diffusers",
  };
  return names[backend] || backend;
}

export default function HardwareFooter({ hardware, backendConnected }: Props) {
  if (!backendConnected) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__group">
          <span className="hw-footer__dot hw-footer__dot--disconnected" />
          <span>Backend disconnected</span>
        </div>
      </footer>
    );
  }

  if (!hardware) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__group">
          <span className="hw-footer__dot hw-footer__dot--detecting" />
          <span>Detecting hardware...</span>
        </div>
      </footer>
    );
  }

  const acc = hardware.recommended_accelerator;
  const gpu = hardware.gpus[0];
  const isMPS = acc === "mps";

  return (
    <footer className="hw-footer">
      {/* Left group — always visible */}
      <div className="hw-footer__group">
        <span className="hw-footer__dot hw-footer__dot--connected" />
        <span>Connected</span>
        <Separator />
        <span className="hw-footer__dot" style={{ backgroundColor: acceleratorColor(acc) }} />
        <span>{gpu ? gpu.name : "CPU only"}</span>
        <Separator />
        <span>{acceleratorLabel(acc)}</span>
      </div>

      {/* Right group — hidden at <1000px */}
      <div className="hw-footer__group hw-footer__group--right">
        {isMPS ? (
          <span>Unified Memory {formatMB(hardware.ram_mb)}</span>
        ) : gpu ? (
          <>
            <span>VRAM {formatMB(gpu.vram_mb)}</span>
            <Separator />
            <span>RAM {formatMB(hardware.ram_mb)}</span>
          </>
        ) : (
          <span>RAM {formatMB(hardware.ram_mb)}</span>
        )}
        {hardware.available_backends && hardware.available_backends.length > 0 && (
          <>
            <Separator />
            <span>
              {hardware.available_backends
                .map(backendDisplayName)
                .join(" + ")}
            </span>
          </>
        )}
      </div>
    </footer>
  );
}
