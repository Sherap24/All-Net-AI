package expo.modules.rimscan

import android.os.Build
import android.util.Base64
import expo.modules.kotlin.modules.Module
import expo.modules.kotlin.modules.ModuleDefinition
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.atomic.AtomicInteger

/** Saves clips, and reads a video on the phone: small grey pictures of one area for src/film/scan.ts, and where the ball is for src/film/look.ts. */
class RimScanModule : Module() {
  private val readers = ConcurrentHashMap<Int, AreaReader>()
  private val finders = ConcurrentHashMap<Int, BallFinder>()
  private val nextId = AtomicInteger(1)
  private var model: BallModel? = null
  private val assets get() = appContext.reactContext?.assets ?: throw IllegalStateException("The app is closing")

  override fun definition() = ModuleDefinition {
    Name("RimScan")

    /**
     * `area` is x, y, width, height as fractions of the picture as shown. `rim` is x, y and radius, and the time at
     * which it is there.
     */
    AsyncFunction("open") { path: String, area: List<Double>, cols: Int, rows: Int, fps: Double, rim: List<Double> ->
      val id = nextId.getAndIncrement()
      readers[id] = AreaReader(path, area, cols, rows, fps, rim)
      id
    }

    /** The next pictures: their times, rows x cols bytes for each, and where the rim is. No times means the end. */
    AsyncFunction("next") { id: Int, count: Int ->
      val batch = readers[id]?.next(count) ?: AreaReader.Batch(emptyList(), ByteArray(0), emptyList())
      mapOf("times" to batch.times, "cells" to Base64.encodeToString(batch.cells, Base64.NO_WRAP), "rims" to batch.rims)
    }

    AsyncFunction("close") { id: Int ->
      readers.remove(id)?.close()
    }

    /** Whether this copy of the app has the ball detector in it. */
    Function("hasBallModel") {
      BallModel.included(assets)
    }

    /** Reads the area during one shot. Gives the moments it has pictures of. */
    AsyncFunction("openShot") { path: String, area: List<Double>, from: Double, to: Double, fps: Double, side: Int, across: Int, rim: List<Double> ->
      val finder = BallFinder(path, area, from, to, fps, side, across, rim)
      val id = nextId.getAndIncrement()
      finders[id] = finder
      mapOf("id" to id, "times" to finder.times)
    }

    /** Looks for balls in some of those moments. See BallFinder.look for what comes back. */
    AsyncFunction("findBalls") { id: Int, moments: List<Int>, least: Double ->
      synchronized(modelLock) {
        val m = model ?: BallModel(assets).also { model = it }
        finders[id]?.look(m, moments, least) ?: emptyList()
      }
    }

    AsyncFunction("closeShot") { id: Int ->
      finders.remove(id)
      Unit
    }

    /** The detector takes a lot of memory, so it is only kept while shots are being called. */
    AsyncFunction("closeBallModel") {
      dropModel()
    }

    /** Older versions of Android need permission to touch the gallery, which this app does not ask for. */
    Function("canSaveClips") {
      Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
    }

    /** `from` and `to` in seconds. `slower` 4 plays at a quarter of the speed. */
    AsyncFunction("saveClip") { path: String, from: Double, to: Double, slower: Double, name: String ->
      if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) throw IllegalStateException("Needs Android 10")
      val resolver = appContext.reactContext?.contentResolver ?: throw IllegalStateException("The app is closing")
      ClipSaver.save(resolver, path, (from * 1e6).toLong(), (to * 1e6).toLong(), slower, name)
    }

    OnDestroy {
      readers.values.forEach { it.close() }
      readers.clear()
      finders.clear()
      dropModel()
    }
  }

  private val modelLock = Any()

  private fun dropModel() = synchronized(modelLock) {
    model?.close()
    model = null
  }
}
