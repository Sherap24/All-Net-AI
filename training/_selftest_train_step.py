"""Helper for selftest_pipeline.py: 1-epoch CPU train, resume, ONNX export (needs rfdetr)."""

import sys
from pathlib import Path

dataset, work, resolution = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3])

from rfdetr import RFDETRSmall  # noqa: E402

work.mkdir(parents=True, exist_ok=True)
# checkpoint_interval must not be 1: with 1, rfdetr writes no last.ckpt and archives every epoch.
common = dict(dataset_dir=str(dataset), batch_size=4, grad_accum_steps=1, lr=1e-4, num_workers=0,
              checkpoint_interval=2, log_per_class_metrics=True, tensorboard=False, output_dir=str(work),
              device="cpu")
model = RFDETRSmall(resolution=resolution)
model.train(epochs=1, **common)
print("FILES AFTER EPOCH 1:", sorted(p.name for p in work.iterdir()))
last = work / "last.ckpt"
assert last.exists(), "last.ckpt missing"

model2 = RFDETRSmall(resolution=resolution)
model2.train(epochs=2, resume=str(last), **common)
print("FILES AFTER RESUME:", sorted(p.name for p in work.iterdir()))
print("class_names:", model2.class_names)
metrics = model2.evaluate(dataset_dir=str(dataset), split="test", batch_size=4, num_workers=0, device="cpu")
print("EVAL KEYS:", sorted(metrics)[:60])
out = model2.export(output_dir=str(work), format="onnx", opset_version=17)
print("EXPORTED:", out)
