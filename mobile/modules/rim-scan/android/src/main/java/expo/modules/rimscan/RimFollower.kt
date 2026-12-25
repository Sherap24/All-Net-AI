package expo.modules.rimscan

import android.graphics.ImageFormat
import android.media.Image
import kotlin.math.abs
import kotlin.math.atan2
import kotlin.math.ceil
import kotlin.math.cos
import kotlin.math.hypot
import kotlin.math.max
import kotlin.math.min
import kotlin.math.roundToInt
import kotlin.math.sin
import kotlin.math.sqrt

/** Where the rim is: the middle and its width `k` in pixels of the picture as shown, and how far the camera is turned. */
class Place(val x: Double, val y: Double, val k: Double, val a: Double, val moving: Boolean = false) {
  /** A point given in rim widths from the middle of the rim. */
  fun across(u: Double, v: Double) = x + k * (cos(a) * u - sin(a) * v)
  fun down(u: Double, v: Double) = y + k * (sin(a) * u + cos(a) * v)
}

/** The brightness of a decoded picture, by pixel of the picture as shown. */
class Luma(image: Image, rotation: Int) {
  private val plane = image.planes[0]
  private val buf = plane.buffer
  val w: Int
  val h: Int
  private val start: Int
  private val right: Int
  private val down: Int

  init {
    val crop = image.cropRect
    val (sw, sh) = crop.width() to crop.height()
    val (px, row) = plane.pixelStride to plane.rowStride
    val turned = rotation == 90 || rotation == 270
    w = if (turned) sh else sw
    h = if (turned) sw else sh
    // Ten-bit pictures store the brightness in the upper byte of two.
    val first = crop.top * row + crop.left * px + if (image.format == ImageFormat.YCBCR_P010) 1 else 0
    start = first + when (rotation) {
      90 -> (sh - 1) * row
      180 -> (sh - 1) * row + (sw - 1) * px
      270 -> (sw - 1) * px
      else -> 0
    }
    right = when (rotation) { 90 -> -row; 180 -> -px; 270 -> row; else -> px }
    down = when (rotation) { 90 -> px; 180 -> -row; 270 -> -px; else -> row }
  }

  fun at(x: Int, y: Int) = buf.get(start + x * right + y * down).toInt() and 0xff
}

/**
 * Follows the rim while the camera moves, by what is around it: the backboard, the wall, the trees. People and balls in
 * front of it are left out, because they do not move with the rest. On a stand the place never changes.
 * scripts/film-calls/follow-rim.mjs does the same on a computer; change both.
 */
class RimFollower(small: Small, private val f: Int, place: Place) {
  /** A picture made smaller. */
  class Small(val d: FloatArray, val w: Int, val h: Int) {
    /** The value between pixels, or NaN outside. */
    fun value(x: Double, y: Double): Double {
      if (!(x >= 1 && y >= 1 && x < w - 2 && y < h - 2)) return Double.NaN
      val i = x.toInt()
      val j = y.toInt()
      val u = x - i
      val v = y - j
      val o = j * w + i
      return (d[o] * (1 - u) + d[o + 1] * u) * (1 - v) + (d[o + w] * (1 - u) + d[o + w + 1] * u) * v
    }

    fun half() = shrink(w, h, 2) { x, y -> d[y * w + x] }
  }

  /** How the surroundings looked with the rim at a place, from a rough look to a fine one. */
  private class View(val place: Place, val looks: List<FloatArray>)
  private class Fit(val place: Place, val view: View, val match: Double)

  private val views = ArrayList<View>()
  private var view: View
  private var place: Place? = null
  private var speedX = 0.0
  private var speedY = 0.0
  private var missed = 0
  private var held = place
  private var width = 0
  private var height = 0
  private var movedAt = Double.NEGATIVE_INFINITY
  private var seenAt = 0.0

  /**
   * Nothing to hold on to, such as a plain wall: pushed aside, it mostly does not find the way back in the same picture.
   * Then the camera has to stand still, as it always had to. The busiest spot is left out: on a plain wall that is
   * the rim itself, which the ball covers, or the ball, which does not stay.
   */
  private val plain: Boolean

  init {
    val sizes = sizes(small)
    // The rim is in this picture, wherever that is.
    width = small.w * f
    height = small.h * f
    view = remember(sizes, place)
    views.add(view)
    val rest = withoutOneThing(view)
    plain = listOf(NUDGE to 0.0, -NUDGE to 0.0, 0.0 to NUDGE, 0.0 to -NUDGE).count { (u, v) ->
      val back = settle(sizes, rest, Place(place.x + u * place.k, place.y + v * place.k, place.k, place.a), PART)?.place
      back == null || hypot(back.x - place.x, back.y - place.y) > STILL * place.k || abs(back.k / place.k - 1) > STILL_SIZE
    } > 1
  }

  /** The view without the square in which the brightness changes most. */
  private fun withoutOneThing(view: View): View {
    val n = POINTS_A_RIM[2]
    val cols = (2 * SIDE * n).roundToInt() + 1
    val rows = ((UP + DOWN) * n).roundToInt() + 1
    val px = view.looks[2]
    val size = (ONE_THING * n).roundToInt()
    // Sums over everything above and to the left, so any square takes four of them.
    val sums = DoubleArray((cols + 1) * (rows + 1))
    for (j in 0 until rows) for (i in 0 until cols) {
      val o = j * cols + i
      val right = if (i + 1 < cols) px[o + 1].toDouble() - px[o] else 0.0
      val down = if (j + 1 < rows) px[o + cols].toDouble() - px[o] else 0.0
      val change = if ((right + down).isNaN()) 0.0 else right * right + down * down
      val at = (j + 1) * (cols + 1) + i + 1
      sums[at] = change + sums[at - 1] + sums[at - cols - 1] - sums[at - cols - 2]
    }
    var most = -1.0
    var left = 0
    var top = 0
    for (j in 0..rows - size) for (i in 0..cols - size) {
      val a = j * (cols + 1) + i
      val b = a + size * (cols + 1)
      val sum = sums[b + size] - sums[b] - sums[a + size] + sums[a]
      if (sum > most) {
        most = sum
        left = i
        top = j
      }
    }
    val x = left.toDouble() / n - SIDE
    val y = top.toDouble() / n - UP
    return View(view.place, view.looks.mapIndexed { level, look ->
      val spots = SPOTS[level]
      FloatArray(look.size) {
        val u = spots[it * 2]
        val v = spots[it * 2 + 1]
        val inside = u >= x - 1e-9 && u <= x + ONE_THING && v >= y - 1e-9 && v <= y + ONE_THING
        if (inside) Float.NaN else look[it]
      }
    })
  }

  private fun sizes(small: Small): List<Small> = small.half().let { listOf(it, it, small) }

  private fun scale(level: Int) = (if (level == 2) f else f * 2).toDouble()

  private fun look(sizes: List<Small>, level: Int, p: Place): FloatArray {
    val s = scale(level)
    val c = cos(p.a) * p.k / s
    val d = sin(p.a) * p.k / s
    val x = p.x / s - 0.5
    val y = p.y / s - 0.5
    val spots = SPOTS[level]
    return FloatArray(spots.size / 2) {
      val u = spots[it * 2]
      val v = spots[it * 2 + 1]
      sizes[level].value(x + c * u - d * v, y + d * u + c * v).toFloat()
    }
  }

  private fun remember(sizes: List<Small>, p: Place) = View(p, List(3) { look(sizes, it, p) })

  /** How alike two looks are, whatever the light: 1 is the same. -1 when too little of it can be seen. */
  private fun alike(a: FloatArray, b: FloatArray, part: Double = PART): Double {
    var n = 0
    var sa = 0.0
    var sb = 0.0
    var saa = 0.0
    var sbb = 0.0
    var sab = 0.0
    for (i in a.indices) {
      val p = a[i].toDouble()
      val q = b[i].toDouble()
      if (p.isNaN() || q.isNaN()) continue
      n++
      sa += p
      sb += q
      saa += p * p
      sbb += q * q
      sab += p * q
    }
    if (n < a.size * part) return -1.0
    val va = saa - sa * sa / n
    val vb = sbb - sb * sb / n
    // A plain wall matches anything.
    return if (va > n && vb > n) (sab - sa * sb / n) / sqrt(va * vb) else -1.0
  }

  /** Moves, sizes and turns the place until the view fits, a step at a time. What does not fit, such as people, counts less. */
  private fun fit(sizes: List<Small>, level: Int, view: View, from: Place, steps: Int): Place? {
    val p = sizes[level]
    val s = scale(level)
    val want = view.looks[level]
    val spots = SPOTS[level]
    var x = from.x / s - 0.5
    var y = from.y / s - 0.5
    var c = cos(from.a) * from.k / s
    var d = sin(from.a) * from.k / s
    // The light: seen = gain * remembered + lift.
    var gain = 1.0
    var lift = 0.0
    var n = 0
    look(sizes, level, from).forEachIndexed { i, v ->
      if (!v.isNaN() && !want[i].isNaN()) {
        lift += v - want[i]
        n++
      }
    }
    if (n > 0) lift /= n
    var usual = 20.0
    val off = DoubleArray(want.size)
    val j = DoubleArray(6)
    for (step in 0 until steps) {
      val a = DoubleArray(36)
      val b = DoubleArray(6)
      var count = 0
      for (i in want.indices) {
        val t = want[i].toDouble()
        if (t.isNaN()) continue
        val qx = spots[i * 2]
        val qy = spots[i * 2 + 1]
        val u = x + c * qx - d * qy
        val v = y + d * qx + c * qy
        val gx = p.value(u + 0.5, v) - p.value(u - 0.5, v)
        val gy = p.value(u, v + 0.5) - p.value(u, v - 0.5)
        val e = gain * t + lift - p.value(u, v)
        if ((e + gx + gy).isNaN()) continue
        off[count++] = abs(e)
        val r = e / (usual * 3)
        if (abs(r) >= 1) continue
        val weight = (1 - r * r) * (1 - r * r)
        j[0] = gx
        j[1] = gy
        j[2] = gx * qx + gy * qy
        j[3] = gy * qx - gx * qy
        j[4] = -t
        j[5] = -1.0
        for (m in 0 until 6) {
          b[m] += weight * j[m] * e
          for (o in m until 6) a[m * 6 + o] += weight * j[m] * j[o]
        }
      }
      if (count < want.size * PART) return null
      off.sort(0, count)
      // Not stricter all at once: on a plain wall the few edges are what does not fit yet, and all there is to go by.
      usual = max(max(2.0, off[count / 2] * 1.48), usual * 0.7)
      if (!solve(a, b)) return null
      x += b[0]
      y += b[1]
      c += b[2]
      d += b[3]
      gain += b[4]
      lift += b[5]
      if (step > 1 && abs(b[0]) + abs(b[1]) < 0.01) break
    }
    val out = Place((x + 0.5) * s, (y + 0.5) * s, hypot(c, d) * s, atan2(d, c))
    return if ((out.x + out.y + out.k).isFinite() && out.k > 0) out else null
  }

  private fun settle(sizes: List<Small>, view: View, from: Place, part: Double): Fit? {
    val rough = fit(sizes, 1, view, from, 12) ?: return null
    val p = fit(sizes, 2, view, rough, 8) ?: return null
    if (p.k < view.place.k * 0.4 || p.k > view.place.k * 2.5 || abs(p.a) > 0.6) return null
    // Its surroundings may still be in the picture when the rim itself is not.
    if (p.x < 0 || p.y < 0 || p.x >= width || p.y >= height) return null
    return Fit(p, view, alike(view.looks[2], look(sizes, 2, p), part))
  }

  /** The best rough match within `reach` rim widths. */
  private fun search(sizes: List<Small>, view: View, from: Place, reach: Double): Place {
    val step = from.k * 0.3
    var best = from
    var most = -2.0
    val right = min(width.toDouble(), from.x + reach * from.k)
    val bottom = min(height.toDouble(), from.y + reach * from.k)
    var y = max(0.0, from.y - reach * from.k)
    while (y <= bottom) {
      var x = max(0.0, from.x - reach * from.k)
      while (x <= right) {
        val p = Place(x, y, from.k, from.a)
        val m = alike(view.looks[0], look(sizes, 0, p))
        if (m > most) {
          most = m
          best = p
        }
        x += step
      }
      y += step
    }
    return best
  }

  /** The next picture. Gives the place and whether the camera moves, or null when the rim cannot be seen. */
  fun next(t: Double, picture: Luma): Place? {
    if (plain) return held
    val found = find(t, picture)
    if (found != null) seenAt = t
    val stood = seenAt - movedAt >= CALM_S && t - seenAt < COVERED_S
    return found ?: if (stood) held.let { Place(it.x, it.y, it.k, it.a) } else null
  }

  private fun find(t: Double, picture: Luma): Place? {
    if (missed > PATIENCE && missed % SEARCH_EVERY != 0) {
      missed++
      return null
    }
    val sizes = sizes(shrink(picture, f))
    width = picture.w
    height = picture.h
    var best: Fit? = null
    val near = place?.takeIf { missed <= PATIENCE }
    fun attempt(v: View, from: Place) {
      val r = settle(sizes, v, from, if (near != null) PART else PART_AGAIN) ?: return
      if (near != null && (hypot(r.place.x - near.x, r.place.y - near.y) > JUMP * near.k * (missed + 1) || abs(r.place.k / near.k - 1) > GROWTH)) return
      if (r.match > (best?.match ?: -2.0)) best = r
    }
    if (near != null) {
      val here = Place(near.x + speedX, near.y + speedY, near.k, near.a)
      attempt(view, here)
      if ((best?.match ?: -2.0) < FINE) attempt(view, search(sizes, view, here, 2.0))
      if ((best?.match ?: -2.0) < NEW_VIEW) for (v in views) if (v !== view) attempt(v, best?.takeIf { it.match > MATCH }?.place ?: here)
    } else {
      for (v in views) {
        // It is mostly still where it was. The search is coarse and can miss it.
        attempt(v, v.place)
        if ((best?.match ?: -2.0) > FINE) break
        for (z in doubleArrayOf(1.0, 0.85, 1.18)) attempt(v, search(sizes, v, Place(v.place.x, v.place.y, v.place.k * z, v.place.a), 1e6))
        if ((best?.match ?: -2.0) > FINE) break
      }
      if ((best?.match ?: -2.0) < MATCH_AGAIN) best = null
    }
    val got = best
    if (got == null || got.match < MATCH) {
      missed++
      speedX = 0.0
      speedY = 0.0
      return null
    }
    val now = got.place
    val before = place?.takeIf { missed == 0 }
    speedX = if (before != null) now.x - before.x else 0.0
    speedY = if (before != null) now.y - before.y else 0.0
    place = now
    view = got.view
    missed = 0
    if (got.match < NEW_VIEW && got.match > CLEAR_ENOUGH && views.size < MOST_VIEWS) {
      view = remember(sizes, now)
      views.add(view)
    }
    // On a stand it stays exactly where the player put it.
    if (hypot(now.x - held.x, now.y - held.y) > STILL * now.k || abs(now.k / held.k - 1) > STILL_SIZE || abs(now.a - held.a) > STILL_TURN) {
      held = now
      movedAt = t
    }
    val moving = t - movedAt < CALM_S
    val p = if (moving) now else held
    return Place(p.x, p.y, p.k, p.a, moving)
  }

  companion object {
    /** The surroundings that are remembered, in rim widths. More above, because people move about below. */
    private const val SIDE = 4.5
    private const val UP = 4.0
    private const val DOWN = 2.5

    /** Points a rim width, from a rough look to a fine one. */
    private val POINTS_A_RIM = listOf(2, 3, 6)

    /** Across and down for each point. */
    private val SPOTS = POINTS_A_RIM.map { n ->
      val cols = (2 * SIDE * n).roundToInt() + 1
      val rows = ((UP + DOWN) * n).roundToInt() + 1
      DoubleArray(cols * rows * 2) { if (it % 2 == 0) (it / 2 % cols).toDouble() / n - SIDE else (it / 2 / cols).toDouble() / n - UP }
    }

    /** Pictures are made smaller until the rim is about this many pixels wide. */
    private const val RIM_PX = 11

    /** How well the surroundings must match, from -1 to 1. Stricter when the rim was out of view. */
    private const val MATCH = 0.6
    private const val MATCH_AGAIN = 0.8
    private const val FINE = 0.85

    /** Remember how it looks now when it has changed this much, as when walking closer. */
    private const val NEW_VIEW = 0.82
    private const val CLEAR_ENOUGH = 0.7
    private const val MOST_VIEWS = 12

    /** This many pictures without the rim, and it is looked for everywhere. */
    private const val PATIENCE = 6

    /** That takes long, so only in every so many pictures. */
    private const val SEARCH_EVERY = 5

    /** How much of the surroundings must be in the picture. */
    private const val PART = 0.35
    private const val PART_AGAIN = 0.6

    /** From one picture to the next the rim moves less than this many rim widths, and its size changes less than this. */
    private const val JUMP = 2.5
    private const val GROWTH = 0.1

    /** Smaller moves than this, in rim widths, are not the camera. */
    private const val STILL = 0.03
    private const val STILL_SIZE = 0.015
    private const val STILL_TURN = 0.012

    /** After a move, how long until the camera counts as still. */
    private const val CALM_S = 1.5

    /** A camera on a stand is trusted to stay where it was for this long while something hides the rim. */
    private const val COVERED_S = 3.0
    private const val NUDGE = 0.2

    /** One thing in the picture, such as a ball with its blur, is within a square of this many rim widths. */
    private const val ONE_THING = 1.6

    /** `rim` is x, y and radius in fractions of the picture as shown, and the time at which it is there. */
    fun open(path: String, rim: List<Double>): RimFollower {
      val atUs = (rim[3] * 1_000_000).toLong()
      val video = VideoReader(path, atUs)
      try {
        var small: Small? = null
        var f = 1
        var place: Place? = null
        var best = Long.MAX_VALUE
        var past = false
        // The picture nearest to that time. Only those shortly before it are worth making small.
        while (!past) {
          val more = video.step({ it >= atUs - 100_000 }) { t, image ->
            if (abs(t - atUs) < best) {
              best = abs(t - atUs)
              val picture = Luma(image, video.rotation)
              val k = 2 * rim[2] * picture.w
              f = max(1, (k / RIM_PX).toInt())
              place = Place(rim[0] * picture.w, rim[1] * picture.h, k, 0.0)
              small = shrink(picture, f)
            }
            past = t >= atUs
          }
          if (!more) break
        }
        return RimFollower(small ?: throw IllegalStateException("No picture at that time"), f, place!!)
      } finally {
        video.close()
      }
    }

    fun shrink(picture: Luma, f: Int) = shrink(picture.w, picture.h, f) { x, y -> picture.at(x, y).toFloat() }

    /** Every f x f pixels become one, from at most nine of them. */
    private inline fun shrink(w: Int, h: Int, f: Int, at: (Int, Int) -> Float): Small {
      val cols = w / f
      val rows = h / f
      val d = FloatArray(cols * rows)
      val s = ceil(f / 3.0).toInt()
      val across = ceil(f / s.toDouble()).toInt()
      for (y in 0 until rows) for (x in 0 until cols) {
        var sum = 0f
        for (j in 0 until across) for (i in 0 until across) sum += at(x * f + i * s, y * f + j * s)
        d[y * cols + x] = sum / (across * across)
      }
      return Small(d, cols, rows)
    }

    /** Solves six equations; the answer replaces `b`. False if they do not settle it. */
    private fun solve(a: DoubleArray, b: DoubleArray): Boolean {
      val n = 6
      for (i in 0 until n) {
        for (j in 0 until i) a[i * n + j] = a[j * n + i]
        a[i * n + i] *= 1.0001
      }
      for (c in 0 until n) {
        var m = c
        for (r in c + 1 until n) if (abs(a[r * n + c]) > abs(a[m * n + c])) m = r
        if (abs(a[m * n + c]) < 1e-9) return false
        if (m != c) {
          for (j in 0 until n) a[c * n + j] = a[m * n + j].also { a[m * n + j] = a[c * n + j] }
          b[c] = b[m].also { b[m] = b[c] }
        }
        for (r in c + 1 until n) {
          val q = a[r * n + c] / a[c * n + c]
          for (j in c until n) a[r * n + j] -= q * a[c * n + j]
          b[r] -= q * b[c]
        }
      }
      for (c in n - 1 downTo 0) {
        for (j in c + 1 until n) b[c] -= a[c * n + j] * b[j]
        b[c] /= a[c * n + c]
      }
      return true
    }
  }
}
