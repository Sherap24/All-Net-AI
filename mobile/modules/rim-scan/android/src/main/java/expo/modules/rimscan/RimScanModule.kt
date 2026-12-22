package expo.modules.rimscan

import android.util.Base64
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

/** Reads a video on the phone and hands back small grey pictures of one area. See src/film/scan.ts. */
class RimScanModule : Module() {
  private val readers = ConcurrentHashMap<Int, AreaReader>()
  private val nextId = AtomicInteger(1)

  override fun definition() = ModuleDefinition {
    Name("RimScan")

    /** `area` is x, y, width, height as fractions of the picture as shown. */
    AsyncFunction("open") { path: String, area: List<Double>, cols: Int, rows: Int, fps: Double ->
      val id = nextId.getAndIncrement()
      readers[id] = AreaReader(path, area, cols, rows, fps)
      id
    }

    /** The next pictures: their times, and rows x cols bytes for each. No times means the end. */
    AsyncFunction("next") { id: Int, count: Int ->
      val batch = readers[id]?.next(count) ?: AreaReader.Batch(emptyList(), ByteArray(0))
      mapOf("times" to batch.times, "cells" to Base64.encodeToString(batch.cells, Base64.NO_WRAP))
    }

    AsyncFunction("close") { id: Int ->
      readers.remove(id)?.close()
    }

    OnDestroy {
      readers.values.forEach { it.close() }
      readers.clear()
    }
  }
}
