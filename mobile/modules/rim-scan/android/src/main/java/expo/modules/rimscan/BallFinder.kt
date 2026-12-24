package expo.modules.rimscan

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.res.AssetManager
import android.graphics.ImageFormat
import android.media.Image
import android.media.MediaFormat
import java.io.FileInputStream
import java.io.IOException
import java.nio.ByteBuffer
import java.nio.ByteOrder
import java.nio.channels.FileChannel
import kotlin.math.ceil
import kotlin.math.exp
import kotlin.math.max
import kotlin.math.min

/**
 * The trained ball detector (RF-DETR, run with ONNX Runtime on the phone). The model is not in the repository:
 * scripts/android/sign.sh puts it in the finished app. Without it the player calls every shot.
 */
class BallModel(assets: AssetManager) {
  private val env = OrtEnvironment.getEnvironment()
  private val session: OrtSession
  private val input: String

  init {
    OrtSession.SessionOptions().use { o ->
      // The fast cores of most phones. More only makes them wait for the slow ones.
      o.setIntraOpNumThreads(min(4, max(1, Runtime.getRuntime().availableProcessors() / 2)))
      session = env.createSession(bytes(assets), o)
    }
    input = session.inputNames.first()
  }

  private fun bytes(assets: AssetManager): ByteBuffer =
    try {
      assets.openFd(ASSET).use { fd ->
        FileInputStream(fd.fileDescriptor).use { it.channel.map(FileChannel.MapMode.READ_ONLY, fd.startOffset, fd.length) }
      }
    } catch (_: IOException) {
      // Compressed inside the app, so it has to be unpacked first.
      val b = assets.open(ASSET).use { it.readBytes() }
      ByteBuffer.allocateDirect(b.size).order(ByteOrder.nativeOrder()).put(b).apply { rewind() }
    }

  /** Boxes as centre and size, in fractions of the sheet, and how sure it is that each one is a ball. */
  fun look(sheet: ByteBuffer, side: Int, found: (FloatArray, Float) -> Unit) {
    val s = side.toLong()
    OnnxTensor.createTensor(env, sheet.asFloatBuffer(), longArrayOf(1, 3, s, s)).use { tensor ->
      session.run(mapOf(input to tensor)).use { out ->
        @Suppress("UNCHECKED_CAST")
        val boxes = (out.get("dets").get().value as Array<Array<FloatArray>>)[0]
        @Suppress("UNCHECKED_CAST")
        val classes = (out.get("labels").get().value as Array<Array<FloatArray>>)[0]
        for (q in boxes.indices) found(boxes[q], 1 / (1 + exp(-classes[q][BALL])))
      }
    }
  }

  fun close() = session.close()

  companion object {
    const val ASSET = "ball-finder.onnx"
    /** The order it was trained with: basketball, rim, backboard. */
    private const val BALL = 0

    fun included(assets: AssetManager) = assets.list("")?.contains(ASSET) == true
  }
}

/**
 * The area around the rim during one shot. Keeps a small colour picture of each moment, and lays several side by side
 * for the detector, which takes one large square. The area moves with the rim. `rim` is where it is at one time in the
 * shot: x, y, radius and that time. See src/film/look.ts.
 */
class BallFinder(path: String, private val area: List<Double>, from: Double, to: Double, fps: Double, private val side: Int, private val across: Int, private val rim: List<Double>) {
  private val tile = side / across
  private val follower = RimFollower.open(path, rim)
  private val pictures = ArrayList<ByteArray>()
  val times = ArrayList<Double>()

  init {
    val fromUs = (from * 1_000_000).toLong()
    val toUs = (to * 1_000_000).toLong()
    val stepUs = (1_000_000 / fps).toLong()
    val video = VideoReader(path, fromUs)
    try {
      var dueUs = fromUs
      var past = false
      while (!past) {
        val more = video.step({ t ->
          past = t > toUs
          !past && t >= dueUs
        }) { t, image ->
          dueUs = t + stepUs * 3 / 4
          val seconds = t / 1_000_000.0
          // A moment in which the rim cannot be seen says nothing about where the ball is from it.
          follower.next(seconds, Luma(image, video.rotation))?.let {
            pictures.add(cut(image, video.rotation, video.colours(), it))
            times.add(seconds)
          }
        }
        if (!more) break
      }
    } finally {
      video.close()
    }
  }

  /** Looks at these moments. Six numbers for each ball: moment, centre and size in fractions of the area, how sure. */
  fun look(model: BallModel, moments: List<Int>, least: Double): List<Double> {
    val out = ArrayList<Double>()
    val sheet = ByteBuffer.allocateDirect(4 * 3 * side * side).order(ByteOrder.nativeOrder())
    val f = sheet.asFloatBuffer()
    for (some in moments.filter { it in pictures.indices }.chunked(across * across)) {
      for (i in 0 until 3 * side * side) f.put(i, 0f)
      some.forEachIndexed { slot, m -> lay(pictures[m], slot, f) }
      val balls = ArrayList<DoubleArray>()
      model.look(sheet, side) { b, sure ->
        if (sure >= least) {
          val x = b[0].toDouble() * side / tile
          val y = b[1].toDouble() * side / tile
          val col = x.toInt()
          val row = y.toInt()
          val slot = row * across + col
          if (x >= 0 && y >= 0 && col < across && slot < some.size) {
            balls.add(doubleArrayOf(some[slot].toDouble(), x - col, y - row, b[2].toDouble() * side / tile, b[3].toDouble() * side / tile, sure.toDouble()))
          }
        }
      }
      // The same ball can be reported twice. Keep the surer one.
      balls.sortByDescending { it[5] }
      val kept = ArrayList<DoubleArray>()
      for (b in balls) if (kept.none { it[0] == b[0] && overlap(it, b) > 0.5 }) kept.add(b)
      for (b in kept) for (v in b) out.add(v)
    }
    return out
  }

  private fun lay(rgb: ByteArray, slot: Int, f: java.nio.FloatBuffer) {
    val left = slot % across * tile
    val top = slot / across * tile
    for (c in 0 until 3) for (y in 0 until tile) {
      var at = c * side * side + (top + y) * side + left
      var from = (y * tile) * 3 + c
      for (x in 0 until tile) {
        f.put(at++, ((rgb[from].toInt() and 0xff) / 255f - MEAN[c]) / STD[c])
        from += 3
      }
    }
  }

  private fun overlap(a: DoubleArray, b: DoubleArray): Double {
    fun shared(i: Int, j: Int) = max(0.0, min(a[i] + a[j] / 2, b[i] + b[j] / 2) - max(a[i] - a[j] / 2, b[i] - b[j] / 2))
    val both = shared(1, 3) * shared(2, 4)
    return both / (a[3] * a[4] + b[3] * b[4] - both)
  }

  /** The area as `tile` x `tile` colour pixels. What lies outside the picture stays the detector's average grey. */
  private fun cut(image: Image, rotation: Int, format: MediaFormat?, place: Place): ByteArray {
    val crop = image.cropRect
    val w = crop.width()
    val h = crop.height()
    val out = ByteArray(tile * tile * 3) { i -> (MEAN[i % 3] * 255).toInt().toByte() }
    // Ten-bit pictures store each value in the upper byte of two.
    val high = if (image.format == ImageFormat.YCBCR_P010) 1 else 0
    val (yp, up, vp) = image.planes
    val (yb, ub, vb) = Triple(yp.buffer, up.buffer, vp.buffer)
    val toRgb = Colours.of(format, min(w, h))
    // More than one sample a pixel when the area is much larger than the tile, as in 4K.
    val turned = rotation == 90 || rotation == 270
    val shownW = if (turned) h else w
    val shownH = if (turned) w else h
    val n = min(4, max(1, ceil(area[2] * shownW / tile - 0.25).toInt()))
    val spots = Spots(area, rim, tile * n, tile * n)
    val rgb = FloatArray(3)
    for (y in 0 until tile) for (x in 0 until tile) {
      var ySum = 0f
      var uSum = 0f
      var vSum = 0f
      var count = 0
      for (a in 0 until n) for (b in 0 until n) {
        val across = spots.across(x * n + b, shownW)
        val down = spots.down(y * n + a, shownW, shownH)
        val u = place.across(across, down) / shownW
        val v = place.down(across, down) / shownH
        if (u < 0 || u >= 1 || v < 0 || v >= 1) continue
        val (su, sv) = VideoReader.stored(rotation, u, v)
        val px = max(0.0, su * w - 0.5)
        val py = max(0.0, sv * h - 0.5)
        val x0 = min(w - 1, px.toInt())
        val y0 = min(h - 1, py.toInt())
        val x1 = min(w - 1, x0 + 1)
        val y1 = min(h - 1, y0 + 1)
        val fx = (px - x0).toFloat()
        val fy = (py - y0).toFloat()
        fun luma(xx: Int, yy: Int) = yb.get((crop.top + yy) * yp.rowStride + (crop.left + xx) * yp.pixelStride + high).toInt() and 0xff
        ySum += (luma(x0, y0) * (1 - fx) + luma(x1, y0) * fx) * (1 - fy) + (luma(x0, y1) * (1 - fx) + luma(x1, y1) * fx) * fy
        val cx = (crop.left + min(w - 1, (su * w).toInt().coerceAtLeast(0))) / 2
        val cy = (crop.top + min(h - 1, (sv * h).toInt().coerceAtLeast(0))) / 2
        uSum += ub.get(cy * up.rowStride + cx * up.pixelStride + high).toInt() and 0xff
        vSum += vb.get(cy * vp.rowStride + cx * vp.pixelStride + high).toInt() and 0xff
        count++
      }
      if (count == 0) continue
      toRgb.turn(ySum / count, uSum / count, vSum / count, rgb)
      val at = (y * tile + x) * 3
      for (c in 0 until 3) out[at + c] = (rgb[c] + 0.5f).toInt().coerceIn(0, 255).toByte()
    }
    return out
  }

  private companion object {
    val MEAN = floatArrayOf(0.485f, 0.456f, 0.406f)
    val STD = floatArrayOf(0.229f, 0.224f, 0.225f)
  }
}

/** From a video's brightness and two colour values to red, green and blue. */
class Colours private constructor(kr: Float, kb: Float, private val full: Boolean) {
  private val rv = 2 * (1 - kr)
  private val bu = 2 * (1 - kb)
  private val gu = bu * kb / (1 - kr - kb)
  private val gv = rv * kr / (1 - kr - kb)

  fun turn(y: Float, u: Float, v: Float, out: FloatArray) {
    val l = if (full) y else (y - 16) * 255 / 219
    val k = if (full) 1f else 255f / 224
    val cb = (u - 128) * k
    val cr = (v - 128) * k
    out[0] = l + rv * cr
    out[1] = l - gu * cb - gv * cr
    out[2] = l + bu * cb
  }

  companion object {
    fun of(format: MediaFormat?, short: Int): Colours {
      fun told(key: String) = if (format?.containsKey(key) == true) format.getInteger(key) else 0
      val full = told(MediaFormat.KEY_COLOR_RANGE) == MediaFormat.COLOR_RANGE_FULL
      return when (told(MediaFormat.KEY_COLOR_STANDARD)) {
        MediaFormat.COLOR_STANDARD_BT601_PAL, MediaFormat.COLOR_STANDARD_BT601_NTSC -> Colours(0.299f, 0.114f, full)
        MediaFormat.COLOR_STANDARD_BT2020 -> Colours(0.2627f, 0.0593f, full)
        MediaFormat.COLOR_STANDARD_BT709 -> Colours(0.2126f, 0.0722f, full)
        // Not said: small videos use the older numbers.
        else -> if (short < 720) Colours(0.299f, 0.114f, full) else Colours(0.2126f, 0.0722f, full)
      }
    }
  }
}
