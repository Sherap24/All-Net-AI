package expo.modules.rimscan

import android.graphics.ImageFormat
import android.graphics.Rect
import android.media.Image
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaExtractor
import android.media.MediaFormat
import java.io.ByteArrayOutputStream

/**
 * Decodes a video as fast as the phone can and averages the brightness of one area into cells.
 * Only one picture is in memory at a time, so the length of the video does not matter.
 */
class AreaReader(path: String, private val area: List<Double>, private val cols: Int, private val rows: Int, fps: Double) {
  class Batch(val times: List<Double>, val cells: ByteArray)

  private val extractor = MediaExtractor()
  private var codec: MediaCodec? = null
  private val rotation: Int
  private val info = MediaCodec.BufferInfo()
  private var sent = false
  private var done = false
  private var closed = false
  private val stepUs = (1_000_000 / fps).toLong()
  private var dueUs = Long.MIN_VALUE

  init {
    try {
      extractor.setDataSource(path)
      val track = (0 until extractor.trackCount).firstOrNull {
        extractor.getTrackFormat(it).getString(MediaFormat.KEY_MIME)?.startsWith("video/") == true
      } ?: throw IllegalArgumentException("No video in this file")
      extractor.selectTrack(track)
      val format = extractor.getTrackFormat(track)
      rotation = if (format.containsKey(MediaFormat.KEY_ROTATION)) format.getInteger(MediaFormat.KEY_ROTATION) else 0
      format.setInteger(MediaFormat.KEY_COLOR_FORMAT, MediaCodecInfo.CodecCapabilities.COLOR_FormatYUV420Flexible)
      // Not live playback: go as fast as possible.
      format.setInteger(MediaFormat.KEY_PRIORITY, 1)
      val c = MediaCodec.createDecoderByType(format.getString(MediaFormat.KEY_MIME)!!)
      codec = c
      c.configure(format, null, null, 0)
      c.start()
    } catch (e: Exception) {
      close()
      throw e
    }
  }

  @Synchronized
  fun next(count: Int): Batch {
    val times = ArrayList<Double>(count)
    val out = ByteArrayOutputStream(count * cols * rows)
    val c = codec
    var idle = 0
    while (c != null && !done && !closed && times.size < count) {
      feed(c)
      val i = c.dequeueOutputBuffer(info, 10_000)
      if (i < 0) {
        // A decoder that stays silent for ten seconds is stuck.
        if (i == MediaCodec.INFO_TRY_AGAIN_LATER && ++idle > 1000) throw IllegalStateException("The decoder stopped")
        continue
      }
      idle = 0
      if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) done = true
      val t = info.presentationTimeUs
      if (info.size > 0 && t >= dueUs) {
        // Half a frame early is fine. It keeps 60 a second at an even 30.
        dueUs = t + stepUs * 3 / 4
        c.getOutputImage(i)?.let { image ->
          out.write(average(image))
          times.add(t / 1_000_000.0)
          image.close()
        }
      }
      c.releaseOutputBuffer(i, false)
    }
    return Batch(times, out.toByteArray())
  }

  private fun feed(c: MediaCodec) {
    while (!sent) {
      val i = c.dequeueInputBuffer(0)
      if (i < 0) return
      val n = extractor.readSampleData(c.getInputBuffer(i)!!, 0)
      if (n < 0) {
        c.queueInputBuffer(i, 0, 0, 0, MediaCodec.BUFFER_FLAG_END_OF_STREAM)
        sent = true
      } else {
        c.queueInputBuffer(i, 0, n, extractor.sampleTime, 0)
        extractor.advance()
      }
    }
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
      // Phones store upright video sideways and note how to turn it.
      val (su, sv) = when (rotation) {
        90 -> v to 1 - u
        180 -> 1 - u to 1 - v
        270 -> 1 - v to u
        else -> u to v
      }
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
    codec?.let {
      try {
        it.stop()
      } catch (_: IllegalStateException) {
        // It had already failed.
      }
      it.release()
    }
    codec = null
    extractor.release()
  }

  private companion object {
    const val POINTS = 4
  }
}
