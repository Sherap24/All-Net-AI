package expo.modules.rimscan

import android.media.Image
import android.media.MediaCodec
import android.media.MediaCodecInfo
import android.media.MediaExtractor
import android.media.MediaFormat

/** Decodes a video's pictures in order, as fast as the phone can. Only one is in memory at a time. */
class VideoReader(path: String, fromUs: Long = 0) {
  private val extractor = MediaExtractor()
  private var codec: MediaCodec? = null
  private val info = MediaCodec.BufferInfo()
  private var sent = false
  private var done = false
  private var idle = 0

  /** Phones store upright video sideways and note how to turn it. */
  val rotation: Int

  init {
    try {
      extractor.setDataSource(path)
      val track = (0 until extractor.trackCount).firstOrNull {
        extractor.getTrackFormat(it).getString(MediaFormat.KEY_MIME)?.startsWith("video/") == true
      } ?: throw IllegalArgumentException("No video in this file")
      extractor.selectTrack(track)
      // Decoding can only start at a complete picture, so this may land a little before the time asked for.
      if (fromUs > 0) extractor.seekTo(fromUs, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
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

  /** Goes one step on. A picture is handed to `use` if `want` says so for its time in microseconds. False at the end. */
  fun step(want: (Long) -> Boolean, use: (Long, Image) -> Unit): Boolean {
    val c = codec
    if (c == null || done) return false
    feed(c)
    val i = c.dequeueOutputBuffer(info, 10_000)
    if (i < 0) {
      // A decoder that stays silent for ten seconds is stuck.
      if (i == MediaCodec.INFO_TRY_AGAIN_LATER && ++idle > 1000) throw IllegalStateException("The decoder stopped")
      return true
    }
    idle = 0
    if (info.flags and MediaCodec.BUFFER_FLAG_END_OF_STREAM != 0) done = true
    val t = info.presentationTimeUs
    if (info.size > 0 && want(t)) {
      c.getOutputImage(i)?.let { image ->
        use(t, image)
        image.close()
      }
    }
    c.releaseOutputBuffer(i, false)
    return !done
  }

  /** What the decoder says about the pictures it makes, or null before the first one. */
  fun colours(): MediaFormat? = codec?.outputFormat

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

  fun close() {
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

  companion object {
    /** Where a point of the picture as shown is in the stored one. Both in fractions. */
    fun stored(rotation: Int, u: Double, v: Double): Pair<Double, Double> = when (rotation) {
      90 -> v to 1 - u
      180 -> 1 - u to 1 - v
      270 -> 1 - v to u
      else -> u to v
    }
  }
}
