package expo.modules.rimscan

import java.io.ByteArrayOutputStream

/**
 * Decodes a video as fast as the phone can and averages the brightness of one area into cells. The area was made for the
 * rim where the player marked it, and moves with the rim when the camera does.
 * Only one picture is in memory at a time, so the length of the video does not matter.
 */
class AreaReader(path: String, area: List<Double>, private val cols: Int, private val rows: Int, fps: Double, private val rim: List<Double>) {
  /** `rims` has five numbers a picture: x, y and radius as fractions, the turn, and 1 if the camera moves. Radius 0: not in view. */
  class Batch(val times: List<Double>, val cells: ByteArray, val rims: List<Double>)

  private val follower = RimFollower.open(path, rim)
  private val video = VideoReader(path)
  private val spots = Spots(area, rim, cols * POINTS, rows * POINTS)
  private var closed = false
  private val stepUs = (1_000_000 / fps).toLong()
  private var dueUs = Long.MIN_VALUE

  @Synchronized
  fun next(count: Int): Batch {
    val times = ArrayList<Double>(count)
    val rims = ArrayList<Double>(count * 5)
    val out = ByteArrayOutputStream(count * cols * rows)
    while (!closed && times.size < count) {
      val more = video.step({ it >= dueUs }) { t, image ->
        // Half a frame early is fine. It keeps 60 a second at an even 30.
        dueUs = t + stepUs * 3 / 4
        val seconds = t / 1_000_000.0
        val picture = Luma(image, video.rotation)
        val place = follower.next(seconds, picture)
        times.add(seconds)
        if (place == null) {
          out.write(ByteArray(cols * rows))
          repeat(5) { rims.add(0.0) }
        } else {
          out.write(average(picture, place))
          rims.add(place.x / picture.w)
          rims.add(place.y / picture.h)
          rims.add(place.k / picture.w / 2)
          rims.add(place.a)
          rims.add(if (place.moving) 1.0 else 0.0)
        }
      }
      if (!more) break
    }
    return Batch(times, out.toByteArray(), rims)
  }

  /**
   * POINTS x POINTS places for each cell. 0 means outside the picture, so a black cell is 1. A cell that is partly outside
   * does not count while the camera moves, because it changes with every bit that comes in.
   */
  private fun average(picture: Luma, place: Place): ByteArray {
    val sum = IntArray(cols * rows)
    val n = IntArray(cols * rows)
    spots.on(picture.w, picture.h, place) { col, row, x, y ->
      if (x >= 0 && y >= 0 && x < picture.w && y < picture.h) {
        val cell = row / POINTS * cols + col / POINTS
        sum[cell] += picture.at(x.toInt(), y.toInt())
        n[cell]++
      }
    }
    val least = if (place.moving) POINTS * POINTS else 1
    return ByteArray(cols * rows) { if (n[it] < least) 0 else (sum[it] / n[it]).coerceAtLeast(1).toByte() }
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

/**
 * Evenly spread points of an area. `area` is x, y, width, height and `rim` is x, y, radius, in fractions of the picture in
 * which the rim was marked. Gives where those points are in a picture that has the rim at another place.
 */
class Spots(private val area: List<Double>, private val rim: List<Double>, private val cols: Int, private val rows: Int) {
  inline fun on(w: Int, h: Int, place: Place, use: (col: Int, row: Int, x: Double, y: Double) -> Unit) {
    for (row in 0 until rows()) for (col in 0 until cols()) {
      val u = across(col, w)
      val v = down(row, w, h)
      use(col, row, place.across(u, v), place.down(u, v))
    }
  }

  fun cols() = cols
  fun rows() = rows

  /** In rim widths from the middle of the rim. */
  fun across(col: Int, w: Int) = ((area[0] + area[2] * (col + 0.5) / cols) - rim[0]) / (2 * rim[2])
  fun down(row: Int, w: Int, h: Int) = ((area[1] + area[3] * (row + 0.5) / rows) - rim[1]) * h / (2 * rim[2] * w)
}
