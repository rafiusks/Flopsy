/**
 * HardwareBar — always-visible strip showing what hardware Flopsy detected.
 * This is the LM Studio-inspired "you have X GPU with Y VRAM" indicator.
 */

import { HardwareProfile } from "../lib/api";

interface Props {
  hardware: HardwareProfile | null;
  loading: boolean;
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
    cuda: "#76b900",   // NVIDIA green
    mps: "#a855f7",    // Apple purple
    rocm: "#ed1c24",   // AMD red
    directml: "#0078d4", // MS blue
    cpu: "#6b7280",    // Gray
  };
  return colors[acc] || "#6b7280";
}

export default function HardwareBar({ hardware, loading }: Props) {
  if (loading || !hardware) {
    return (
      <div className="hardware-bar">
        <span className="hardware-bar__detecting">Detecting hardware...</span>
      </div>
    );
  }

  const acc = hardware.recommended_accelerator;
  const gpu = hardware.gpus[0];

  return (
    <div className="hardware-bar">
      <div className="hardware-bar__chip" style={{ borderColor: acceleratorColor(acc) }}>
        <span
          className="hardware-bar__dot"
          style={{ backgroundColor: acceleratorColor(acc) }}
        />
        <span className="hardware-bar__label">
          {gpu ? gpu.name : "No GPU detected"}
        </span>
      </div>

      {gpu && (
        <div className="hardware-bar__stat">
          <span className="hardware-bar__stat-label">VRAM</span>
          <span className="hardware-bar__stat-value">{formatMB(gpu.vram_mb)}</span>
        </div>
      )}

      <div className="hardware-bar__stat">
        <span className="hardware-bar__stat-label">RAM</span>
        <span className="hardware-bar__stat-value">{formatMB(hardware.ram_mb)}</span>
      </div>

      <div className="hardware-bar__stat">
        <span className="hardware-bar__stat-label">Backend</span>
        <span className="hardware-bar__stat-value">{acceleratorLabel(acc)}</span>
      </div>
    </div>
  );
}
