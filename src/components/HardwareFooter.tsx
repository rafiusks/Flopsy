/**
 * HardwareFooter — always-visible bottom status bar.
 *
 * Inspired by LM Studio's footer: GPU, VRAM, RAM, accelerator
 * always visible so you never forget what you're working with.
 */

import { HardwareProfile } from "../lib/api";

interface Props {
  hardware: HardwareProfile | null;
  backendConnected: boolean;
}

function formatMB(mb: number): string {
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${mb} MB`;
}

function acceleratorLabel(acc: string): string {
  const labels: Record<string, string> = {
    cuda: "NVIDIA CUDA",
    mps: "Apple Metal",
    rocm: "AMD ROCm",
    directml: "DirectML",
    cpu: "CPU Only",
  };
  return labels[acc] || acc;
}

function acceleratorColor(acc: string): string {
  const colors: Record<string, string> = {
    cuda: "#76b900",
    mps: "#a855f7",
    rocm: "#ed1c24",
    directml: "#0078d4",
    cpu: "#6b7280",
  };
  return colors[acc] || "#6b7280";
}

export default function HardwareFooter({ hardware, backendConnected }: Props) {
  if (!backendConnected) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__item">
          <span className="hw-footer__dot hw-footer__dot--disconnected" />
          <span>Backend disconnected</span>
        </div>
      </footer>
    );
  }

  if (!hardware) {
    return (
      <footer className="hw-footer">
        <div className="hw-footer__item">
          <span className="hw-footer__dot hw-footer__dot--detecting" />
          <span>Detecting hardware...</span>
        </div>
      </footer>
    );
  }

  const acc = hardware.recommended_accelerator;
  const gpu = hardware.gpus[0];

  return (
    <footer className="hw-footer">
      {/* Connection status */}
      <div className="hw-footer__item">
        <span className="hw-footer__dot hw-footer__dot--connected" />
        <span>Connected</span>
      </div>

      <div className="hw-footer__separator" />

      {/* GPU */}
      <div className="hw-footer__item">
        <span className="hw-footer__dot" style={{ backgroundColor: acceleratorColor(acc) }} />
        <span>{gpu ? gpu.name : "No GPU"}</span>
      </div>

      <div className="hw-footer__separator" />

      {/* VRAM */}
      {gpu && (
        <>
          <div className="hw-footer__item">
            <span className="hw-footer__label">VRAM</span>
            <span>{formatMB(gpu.vram_mb)}</span>
          </div>
          <div className="hw-footer__separator" />
        </>
      )}

      {/* RAM */}
      <div className="hw-footer__item">
        <span className="hw-footer__label">RAM</span>
        <span>{formatMB(hardware.ram_mb)}</span>
      </div>

      <div className="hw-footer__separator" />

      {/* Accelerator */}
      <div className="hw-footer__item">
        <span>{acceleratorLabel(acc)}</span>
      </div>
    </footer>
  );
}
