# Flopsy 🐰

**The LM Studio of AI image generation.**

A clean, hardware-aware desktop app for local image generation. No node graphs. No cryptic settings. It detects your GPU, tells you what models will run on your hardware, and lets you generate images with a simple prompt.

## Architecture

```
┌─────────────────────────────────────┐
│  Tauri 2.0 Shell (Rust)             │
│  - Window management                │
│  - Python sidecar lifecycle         │
│  - System-level GPU queries         │
├──────────┬──────────────────────────┤
│  Model   │                          │
│  Browser │   Generate View          │
│  (React) │   (React)               │
│          │                          │
├──────────┴──────────────────────────┤
│  Hardware Bar (GPU / VRAM / RAM)    │
└──────────┬──────────────────────────┘
           │ HTTP (localhost:18423)
┌──────────▼──────────────────────────┐
│  Python Backend (FastAPI)           │
│  - Hardware detection (torch/psutil)│
│  - Model registry + compatibility   │
│  - Diffusers inference engine       │
│  - Auto memory optimization         │
└─────────────────────────────────────┘
```

## Prerequisites

- [Rust](https://rustup.rs/) (for Tauri)
- [Node.js](https://nodejs.org/) >= 18
- Python >= 3.10
- A GPU is recommended but not required (CPU fallback works)

## Quick Start

### 1. Install frontend dependencies

```bash
npm install
```

### 2. Set up the Python backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate  # Windows: .venv\Scripts\activate
pip install -e .
```

**For NVIDIA GPUs**, also install PyTorch with CUDA:
```bash
pip install torch torchvision --index-url https://download.pytorch.org/whl/cu121
```

**For Apple Silicon**, standard PyTorch includes MPS support:
```bash
pip install torch torchvision
```

### 3. Run in development

**Terminal 1** — Start the Python backend:
```bash
cd backend
source .venv/bin/activate
flopsy-backend
```

**Terminal 2** — Start the Tauri dev server:
```bash
npm run tauri dev
```

Or run just the frontend for UI development:
```bash
npm run dev
```

## Project Structure

```
Flopsy/
├── src/                    # React/TypeScript frontend
│   ├── components/         # UI components
│   │   ├── HardwareBar.tsx     # GPU/VRAM/RAM status strip
│   │   ├── ModelBrowser.tsx    # Model cards with compatibility
│   │   └── GenerateView.tsx    # Prompt input + image canvas
│   ├── hooks/              # React hooks for backend communication
│   ├── lib/                # API client
│   ├── App.tsx             # Main app shell
│   └── styles.css          # Dark theme styles
├── src-tauri/              # Rust/Tauri shell
│   └── src/
│       ├── lib.rs          # Tauri commands + plugin setup
│       └── main.rs         # Entry point
├── backend/                # Python inference backend
│   └── flopsy/
│       ├── hardware.py     # GPU/VRAM detection (the secret sauce)
│       ├── models.py       # Model registry + compatibility checks
│       ├── engine.py       # Diffusers inference with auto-optimization
│       └── server.py       # FastAPI server
└── package.json
```

## Key Design Decisions

- **Hardware-first UX**: Like LM Studio, Flopsy shows your hardware profile upfront and filters models by what will actually run. No more OOM surprises.
- **Automatic optimization**: The engine detects your VRAM and applies the right memory optimizations (attention slicing, CPU offloading, fp16) without you touching a setting.
- **Progressive complexity**: Simple by default. Hit "Advanced" only if you want to tweak steps, guidance, seeds, etc.
- **Tauri over Electron**: 10x smaller binary, 5x less RAM, sub-second startup.
- **Python sidecar**: Keeps the full HuggingFace/diffusers ecosystem available without fighting it.
