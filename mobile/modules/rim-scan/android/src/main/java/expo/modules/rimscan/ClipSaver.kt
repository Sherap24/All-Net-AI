package expo.modules.rimscan

import android.content.ContentResolver
import android.content.ContentValues
import android.media.MediaCodec
import android.media.MediaExtractor
import android.media.MediaFormat
import android.media.MediaMuxer
import android.os.Build
import android.os.Environment
import android.provider.MediaStore
import androidx.annotation.RequiresApi
import java.io.FileDescriptor
import java.nio.ByteBuffer

/**
 * Copies part of a video into the gallery. The pictures are copied as they are, not encoded again, so it is quick
 * and loses nothing. Slow motion only spaces them further apart. The clip can start a little early, because a
 * video can only be cut at a complete picture. It has no sound.
 */
@RequiresApi(Build.VERSION_CODES.Q)
object ClipSaver {
  fun save(resolver: ContentResolver, path: String, fromUs: Long, toUs: Long, slower: Double, name: String) {
    val values = ContentValues().apply {
      put(MediaStore.Video.Media.DISPLAY_NAME, name)
      put(MediaStore.Video.Media.MIME_TYPE, "video/mp4")
      put(MediaStore.Video.Media.RELATIVE_PATH, "${Environment.DIRECTORY_MOVIES}/Airball")
      // Other apps see it once it is complete.
      put(MediaStore.Video.Media.IS_PENDING, 1)
    }
    val uri = resolver.insert(MediaStore.Video.Media.getContentUri(MediaStore.VOLUME_EXTERNAL_PRIMARY), values)
      ?: throw IllegalStateException("The gallery did not take the clip")
    try {
      val file = resolver.openFileDescriptor(uri, "rw") ?: throw IllegalStateException("The clip could not be opened")
      file.use { copy(path, fromUs, toUs, slower, it.fileDescriptor) }
      resolver.update(uri, ContentValues().apply { put(MediaStore.Video.Media.IS_PENDING, 0) }, null, null)
    } catch (e: Exception) {
      resolver.delete(uri, null, null)
      throw e
    }
  }

  private fun copy(path: String, fromUs: Long, toUs: Long, slower: Double, out: FileDescriptor) {
    val extractor = MediaExtractor()
    var muxer: MediaMuxer? = null
    try {
      extractor.setDataSource(path)
      val track = (0 until extractor.trackCount).firstOrNull {
        extractor.getTrackFormat(it).getString(MediaFormat.KEY_MIME)?.startsWith("video/") == true
      } ?: throw IllegalArgumentException("No video in this file")
      extractor.selectTrack(track)
      extractor.seekTo(fromUs, MediaExtractor.SEEK_TO_PREVIOUS_SYNC)
      val format = extractor.getTrackFormat(track)
      val m = MediaMuxer(out, MediaMuxer.OutputFormat.MUXER_OUTPUT_MPEG_4)
      muxer = m
      if (format.containsKey(MediaFormat.KEY_ROTATION)) m.setOrientationHint(format.getInteger(MediaFormat.KEY_ROTATION))
      val target = m.addTrack(format)
      m.start()

      var buffer = ByteBuffer.allocateDirect(1 shl 20)
      val info = MediaCodec.BufferInfo()
      val first = extractor.sampleTime
      var written = 0
      // Pictures are stored in the order they are decoded. Stopping at the first one past the end leaves out only
      // pictures that come after it, so none that was copied misses one it is built on.
      while (extractor.sampleTime in 0..toUs) {
        val time = extractor.sampleTime
        val size = extractor.sampleSize.toInt()
        if (size > buffer.capacity()) buffer = ByteBuffer.allocateDirect(size)
        val n = extractor.readSampleData(buffer, 0)
        if (n < 0) break
        // Some videos store pictures from just before a complete one after it. They cannot be shown from here.
        if (time >= first) {
          val key = extractor.sampleFlags and MediaExtractor.SAMPLE_FLAG_SYNC != 0
          info.set(0, n, ((time - first) * slower).toLong(), if (key) MediaCodec.BUFFER_FLAG_KEY_FRAME else 0)
          m.writeSampleData(target, buffer, info)
          written++
        }
        extractor.advance()
      }
      if (written == 0) throw IllegalStateException("Nothing to copy at that time")
      m.stop()
    } finally {
      muxer?.release()
      extractor.release()
    }
  }
}
