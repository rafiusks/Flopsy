# Upscaler & Face Restore Smoke Test Agent

Smoke-tests all post-processing models after dependency changes. Catches compatibility issues (torchvision monkey-patches, GFPGAN API changes, MPS precision) before they hit the server.

## When to Use

- After updating PyTorch, torchvision, basicsr, realesrgan, gfpgan, or facexlib
- After modifying upscaler.py or face_restore.py
- Before committing changes that touch post-processing code

## Test Sequence

Run from `backend/` with the venv activated.

### 1. Import Chain Verification

```bash
.venv/bin/python3 -c "
import sys

# Verify torchvision monkey-patch works
from flopsy.upscaler import UpscalerModel, MODEL_INFO, load_upscaler, upscale, unload
print('[OK] upscaler imports')

from flopsy.face_restore import FaceRestoreModel, MODEL_INFO_FACE, load_face_restorer, restore_faces, unload_face_restorer
print('[OK] face_restore imports')

from basicsr.archs.rrdbnet_arch import RRDBNet
print('[OK] basicsr RRDBNet')

from realesrgan import RealESRGANer
print('[OK] realesrgan')

from gfpgan import GFPGANer
print('[OK] gfpgan')

# Verify monkey-patch landed
assert 'torchvision.transforms.functional_tensor' in sys.modules, 'torchvision monkey-patch missing!'
print('[OK] torchvision monkey-patch active')
"
```

### 2. Real-ESRGAN Load + Inference

```bash
.venv/bin/python3 -c "
from flopsy.upscaler import load_upscaler, upscale, unload, UpscalerModel
from PIL import Image
import numpy as np

state = load_upscaler(UpscalerModel.REALESRGAN_X4PLUS)
print(f'[OK] Real-ESRGAN loaded on {state.device} (half={\"fp16\" if hasattr(state, \"half\") else \"fp32\"})')

img = Image.fromarray(np.random.randint(0, 255, (128, 128, 3), dtype=np.uint8))
result = upscale(state, img, scale=4)
assert result.upscaled_size == (512, 512), f'Expected (512,512), got {result.upscaled_size}'
print(f'[OK] 128x128 -> {result.upscaled_size[0]}x{result.upscaled_size[1]} in {result.time_seconds}s')

result2 = upscale(state, img, scale=2)
assert result2.upscaled_size == (256, 256), f'Expected (256,256), got {result2.upscaled_size}'
print(f'[OK] 128x128 -> {result2.upscaled_size[0]}x{result2.upscaled_size[1]} (2x) in {result2.time_seconds}s')

unload(state)
print('[OK] Real-ESRGAN unloaded')
"
```

### 3. SwinIR Load + Tiled Inference (skip if model not downloaded)

```bash
.venv/bin/python3 -c "
from flopsy.upscaler import load_upscaler, upscale, unload, UpscalerModel, UPSCALER_MODEL_DIR, MODEL_INFO
from PIL import Image
import numpy as np

path = UPSCALER_MODEL_DIR / MODEL_INFO[UpscalerModel.SWINIR_CLASSICAL]['file_name']
if not path.exists():
    print('[SKIP] SwinIR model not downloaded')
    exit(0)

state = load_upscaler(UpscalerModel.SWINIR_CLASSICAL, tile_size=400)
print(f'[OK] SwinIR loaded on {state.device}')

img = Image.fromarray(np.random.randint(0, 255, (128, 128, 3), dtype=np.uint8))
result = upscale(state, img, scale=4)
assert result.upscaled_size == (512, 512), f'Expected (512,512), got {result.upscaled_size}'
print(f'[OK] SwinIR 128x128 -> {result.upscaled_size[0]}x{result.upscaled_size[1]} in {result.time_seconds}s')

unload(state)
print('[OK] SwinIR unloaded')
"
```

### 4. GFPGAN Load + Inference (skip if model not downloaded)

```bash
.venv/bin/python3 -c "
from flopsy.face_restore import load_face_restorer, restore_faces, unload_face_restorer, FaceRestoreModel, FACE_MODEL_DIR, MODEL_INFO_FACE
from PIL import Image
import numpy as np

path = FACE_MODEL_DIR / MODEL_INFO_FACE[FaceRestoreModel.GFPGAN_V14]['file_name']
if not path.exists():
    print('[SKIP] GFPGAN model not downloaded')
    exit(0)

state = load_face_restorer(FaceRestoreModel.GFPGAN_V14)
print(f'[OK] GFPGAN loaded on {state.device}')

# Random noise won't have faces -- should return original unchanged
img = Image.fromarray(np.random.randint(0, 255, (256, 256, 3), dtype=np.uint8))
result = restore_faces(state, img)
assert result.output_size == (256, 256), f'Expected (256,256), got {result.output_size}'
print(f'[OK] No-face image: {result.num_faces_detected} detected, output={result.output_size[0]}x{result.output_size[1]}')

unload_face_restorer(state)
print('[OK] GFPGAN unloaded')
"
```

### 5. Output Size Cap Validation

```bash
.venv/bin/python3 -c "
from flopsy.upscaler import load_upscaler, upscale, unload, UpscalerModel
from PIL import Image
import numpy as np

state = load_upscaler(UpscalerModel.REALESRGAN_X4PLUS)

# 1025x1025 at 4x = 4100 > 4096 cap -- should reject
img = Image.fromarray(np.random.randint(0, 255, (1025, 1025, 3), dtype=np.uint8))
try:
    upscale(state, img, scale=4)
    print('[FAIL] Should have raised ValueError for oversized output')
except ValueError as e:
    print(f'[OK] Size cap enforced: {e}')

unload(state)
"
```

### 6. Engine Integration

```bash
.venv/bin/python3 -c "
from flopsy.engine import InferenceEngine
from PIL import Image
import numpy as np

engine = InferenceEngine()

# Upscale via engine (lazy load)
img = Image.fromarray(np.random.randint(0, 255, (128, 128, 3), dtype=np.uint8))
result = engine.upscale_image(img, scale=4, model='realesrgan-x4plus')
print(f'[OK] Engine upscale: {result.upscaled_size[0]}x{result.upscaled_size[1]}')
assert engine._upscaler_state is not None, 'Upscaler should be cached'
print('[OK] Upscaler state cached after lazy load')

engine.unload_upscaler()
assert engine._upscaler_state is None, 'Upscaler should be None after unload'
print('[OK] Engine unload_upscaler()')
"
```

## Expected Output

All lines should show `[OK]` or `[SKIP]`. Any `[FAIL]` or traceback indicates a regression.
