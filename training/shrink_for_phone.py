"""Makes the phone's version of the trained ball detector: the same model with 8-bit weights, a third of the size.

    python training/shrink_for_phone.py models/rfdetr_ball_rim.onnx ball-finder.onnx

Needs onnx and onnxruntime. mobile/scripts/android/sign.sh puts the result in the app. Check a new one on videos with
known shots (mobile/scripts/film-calls/call-shots.mjs) before using it. Do not commit either file.
"""

import sys

from onnxruntime.quantization import QuantType, quantize_dynamic

source, out = sys.argv[1:]
quantize_dynamic(source, out, op_types_to_quantize=["MatMul"], weight_type=QuantType.QInt8, per_channel=True)
