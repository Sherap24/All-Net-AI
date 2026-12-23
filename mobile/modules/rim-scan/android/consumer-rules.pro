# ONNX Runtime's native code looks its Java classes up by name. A release build that renames or drops them
# crashes the app on the first detector run.
-keep class ai.onnxruntime.** { *; }
