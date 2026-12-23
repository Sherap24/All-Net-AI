package expo.modules.rimscan

import android.graphics.ImageFormat
import android.graphics.Rect
import android.media.Image
import java.io.ByteArrayOutputStream

/**
 * Decodes a video as fast as the phone can and averages the brightness of one area into cells.
 * Only one picture is in memory at a time, so the length of the video does not matter.
 */
class AreaReader(path: String, private val area: List<Double>, private val cols: Int, private val rows: Int, fps: Double) {
  class Batch(val times: List<Double>, val cells: ByteArray)

  private val video = VideoReader(path)
  private var closed = false
  private val stepUs = (1_000_000 / fps).toLong()
  private var dueUs = Long.MIN_VALUE

  @Synchronized
  fun next(count: Int): Batch {
    val times = ArrayList<Double>(count)
    val out = ByteArrayOutputStream(count * cols * rows)
    while (!closed && times.size < count) {
      val more = video.step({ it >= dueUs }) { t, image ->
        // Half a frame early is fine. It keeps 60 a second at an even 30.
        dueUs = t + stepUs * 3 / 4
        out.write(average(image))
        times.add(t / 1_000_000.0)
      }
      if (!more) break
    }
    return Batch(times, out.toByteArray())
  }

  /** Where in the picture's memory to look: POINTS x POINTS places for each cell, or -1 outside it. */
  private var places = IntArray(0)
  private var placesFor = ""

  private fun average(image: Image): ByteArray {
    val y = image.planes[0]
    // Ten-bit pictures store the brightness in the upper byte of two.
    val high = if (image.format == ImageFormat.YCBCR_P010) 1 else 0
    val layout = "${image.cropRect} ${y.rowStride} ${y.pixelStride} $high"
    if (layout != placesFor) {
      places = findPlaces(image.cropRect, y.rowStride, y.pixelStride, high)
      placesFor = layout
    }
    val buf = y.buffer
    val per = POINTS * POINTS
    return ByteArray(cols * rows) { cell ->
      var sum = 0
      var n = 0
      for (k in cell * per until (cell + 1) * per) {
        val at = places[k]
        if (at < 0) continue
        sum += buf.get(at).toInt() and 0xff
        n++
      }
      (if (n > 0) sum / n else 0).toByte()
    }
  }

  private fun findPlaces(crop: Rect, rowStride: Int, pixelStride: Int, high: Int): IntArray {
    val out = IntArray(cols * rows * POINTS * POINTS)
    var k = 0
    for (r in 0 until rows) for (c in 0 until cols) for (a in 0 until POINTS) for (b in 0 until POINTS) {
      val u = area[0] + area[2] * (c + (b + 0.5) / POINTS) / cols
      val v = area[1] + area[3] * (r + (a + 0.5) / POINTS) / rows
      if (u < 0 || u >= 1 || v < 0 || v >= 1) {
        out[k++] = -1
        continue
      }
      val (su, sv) = VideoReader.stored(video.rotation, u, v)
      val px = crop.left + (su * crop.width()).toInt().coerceIn(0, crop.width() - 1)
      val py = crop.top + (sv * crop.height()).toInt().coerceIn(0, crop.height() - 1)
      out[k++] = py * rowStride + px * pixelStride + high
    }
    return out
  }

  // Waits for a batch that is being read, so the decoder is never closed under it.
  @Synchronized
  fun close() {
    if (closed) return
    closed = true
    video.close()
  }

  private companion object {
    const val POINTS = 4
  }
}
