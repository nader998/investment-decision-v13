package com.example.investmentdecision

import android.app.Activity
import android.content.Context
import android.graphics.Color
import android.graphics.Typeface
import android.os.Bundle
import android.view.Gravity
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import org.json.JSONArray
import org.json.JSONObject
import java.text.NumberFormat
import java.util.Locale
import kotlin.math.min

internal data class FundSignalSnapshot(
    val id: String, val fundName: String, val insCode: String, val signalDate: String,
    val signalPrice: Double, val entry1: Double, val entry2: Double,
    val stopLoss: Double, val target1: Double, val target2: Double,
    val emergencyExitDate: String? = null
)
data class FundCloseObservation(val date: String, val close: Double)
internal data class FundSignalOutcome(
    val horizon: Int, val observedDays: Int, val lastDate: String?,
    val entry1Date: String?, val entry2Date: String?, val stopDate: String?,
    val target1Date: String?, val target2Date: String?, val expiredDate: String?,
    val status: String, val profitUnits: Double?, val returnPercent: Double?,
    val emergencyExitDate: String? = null
)

internal object FundSignalEvaluator {
    fun evaluate(signal: FundSignalSnapshot, observations: List<FundCloseObservation>) =
        listOf(1, 3, 5, 10).map { horizon ->
            if (observations.isEmpty()) {
                FundSignalOutcome(horizon, 0, null, null, null, null, null, null, null,
                    "داده تاریخی پس از سیگنال موجود نیست", null, null, signal.emergencyExitDate)
            } else {
                val window = observations.take(horizon)
                val sim = simulate(signal, window)
                val last = window.last()
                val profit = sim.cash + sim.units * last.close - 10.0
                FundSignalOutcome(horizon, window.size, last.date, sim.entry1, sim.entry2,
                    sim.stop, sim.target1, sim.target2, sim.expired, sim.status,
                    profit, profit / 10.0 * 100.0, signal.emergencyExitDate)
            }
        }

    // Returns: cash balance, remaining units, event dates and status.
    private data class Sim(
        val cash: Double, val units: Double, val entry1: String?, val entry2: String?,
        val stop: String?, val target1: String?, val target2: String?,
        val expired: String?, val status: String, val emergencyExit: String?
    )

    private fun simulate(s: FundSignalSnapshot, rows: List<FundCloseObservation>): Sim {
        var cash = 10.0
        var units = 0.0
        var totalBought = 0.0
        var e1: String? = null
        var e2: String? = null
        var stop: String? = null
        var t1: String? = null
        var t2: String? = null
        var expired: String? = null
        var emergencyExit: String? = null
        var status = "در انتظار ورود"
        var done = false

        for (row in rows) {
            val p = row.close
            if (!p.isFinite() || p <= 0.0) continue

            // If price has already closed below stop before entry, do not invent a buy.
            if (e1 == null && p <= s.stopLoss) {
                expired = row.date
                status = "بدون معامله؛ قیمت از حد ضرر عبور کرد"
                done = true
                break
            }
            // Conservative ordering: stop is checked before any further action.
            if (units > 0.0 && p <= s.stopLoss) {
                cash += units * s.stopLoss
                units = 0.0
                stop = row.date
                status = "حد ضرر فعال شد"
                done = true
                break
            }
            // Emergency exit is applied at that session's closing price, after stop-loss priority.
            if (s.emergencyExitDate == row.date) {
                emergencyExit = row.date
                if (units > 0.0) {
                    cash += units * p
                    units = 0.0
                    status = "خروج اضطراری / تغییر روند فعال شد؛ باقی‌مانده در قیمت پایانی فروخته شد"
                } else {
                    status = "سیگنال خروج اضطراری صادر شد؛ موقعیت بازی برای فروش وجود نداشت"
                }
                done = true
                break
            }

            if (!done && e1 == null && p <= s.entry1) {
                val q = 5.0 / s.entry1
                units += q
                totalBought += q
                cash -= 5.0
                e1 = row.date
                status = "ورود اول فعال شد؛ معامله باز"
            }
            // Do not activate a later entry after a partial exit.
            if (!done && e1 != null && e2 == null && t1 == null &&
                p <= s.entry2 && p > s.stopLoss) {
                val q = 5.0 / s.entry2
                units += q
                totalBought += q
                cash -= 5.0
                e2 = row.date
                status = "هر دو ورود فعال شدند؛ معامله باز"
            }
            if (!done && units > 0.0 && t1 == null && p >= s.target1) {
                val q = min(units, totalBought * 0.5)
                cash += q * s.target1
                units -= q
                t1 = row.date
                status = "فروش اول فعال شد؛ نصف مقدار فروخته شد"
            }
            if (!done && units > 0.0 && t1 != null && p >= s.target2) {
                cash += units * s.target2
                units = 0.0
                t2 = row.date
                status = "فروش دوم فعال شد؛ معامله بسته شد"
                done = true
                break
            }
        }
        if (!done && units > 0.0) {
            status = if (t1 != null) "فروش اول انجام شده؛ باقی‌مانده باز و ارزش‌گذاری روزانه"
                else if (e2 != null) "هر دو ورود فعال؛ معامله باز و ارزش‌گذاری روزانه"
                else "ورود اول فعال؛ معامله باز و ارزش‌گذاری روزانه"
        } else if (!done && e1 == null) {
            status = "در انتظار ورود؛ هیچ نقطه ورودی فعال نشده"
        }
        return Sim(cash, units, e1, e2, stop, t1, t2, expired, status, emergencyExit)
    }
}

internal class FundSignalTrackerStore(context: Context) {
    private val prefs = context.getSharedPreferences("gold_fund_signal_tracker", Context.MODE_PRIVATE)
    @Synchronized fun all(): List<FundSignalSnapshot> {
        val raw = prefs.getString("signals", null) ?: return emptyList()
        return try {
            val a = JSONArray(raw)
            (0 until a.length()).mapNotNull { i ->
                val o = a.optJSONObject(i) ?: return@mapNotNull null
                FundSignalSnapshot(o.optString("id"), o.optString("fundName"),
                    o.optString("insCode"), o.optString("signalDate"),
                    o.optDouble("signalPrice", Double.NaN), o.optDouble("entry1", Double.NaN),
                    o.optDouble("entry2", Double.NaN), o.optDouble("stopLoss", Double.NaN),
                    o.optDouble("target1", Double.NaN), o.optDouble("target2", Double.NaN),
                    o.optString("emergencyExitDate").takeIf { it.matches(Regex("\\d{8}")) })
                    .takeIf { it.id.isNotBlank() && it.insCode.isNotBlank() &&
                        it.signalDate.matches(Regex("\\d{8}")) &&
                        listOf(it.signalPrice, it.entry1, it.entry2, it.stopLoss, it.target1, it.target2)
                            .all { n -> n.isFinite() && n > 0.0 } }
            }
        } catch (_: Exception) { emptyList() }
    }

    @Synchronized fun recordEmergencyExit(insCode: String, date: String): Int {
        if (insCode.isBlank() || !date.matches(Regex("\\d{8}"))) return 0
        val old = all()
        var changed = 0
        val updated = old.map { signal ->
            if (signal.insCode == insCode && signal.emergencyExitDate == null &&
                signal.signalDate < date) {
                changed++
                signal.copy(emergencyExitDate = date)
            } else signal
        }
        if (changed > 0) save(updated)
        return changed
    }

    @Synchronized fun addIfNew(s: FundSignalSnapshot): Boolean {
        val old = all()
        if (old.any { it.id == s.id }) return false
        save(old + s)
        return true
    }

    @Synchronized private fun save(signals: List<FundSignalSnapshot>) {
        val a = JSONArray()
        signals.forEach { x ->
            a.put(JSONObject().apply {
                put("id", x.id); put("fundName", x.fundName); put("insCode", x.insCode)
                put("signalDate", x.signalDate); put("signalPrice", x.signalPrice)
                put("entry1", x.entry1); put("entry2", x.entry2); put("stopLoss", x.stopLoss)
                put("target1", x.target1); put("target2", x.target2)
                if (x.emergencyExitDate != null) put("emergencyExitDate", x.emergencyExitDate)
            })
        }
        prefs.edit().putString("signals", a.toString()).apply()
    }
}

class GoldFundSignalTrackerActivity : Activity() {
    private val ink = Color.rgb(30, 41, 59)
    private val muted = Color.rgb(100, 116, 139)
    private val green = Color.rgb(22, 120, 75)
    private val red = Color.rgb(185, 55, 55)
    private val pageColor = Color.rgb(243, 246, 250)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = pageColor
        window.navigationBarColor = pageColor
        window.decorView.systemUiVisibility =
            android.view.View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or
                android.view.View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR
        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = android.view.View.LAYOUT_DIRECTION_RTL
            setPadding(dp(16), dp(16), dp(16), dp(28))
            setBackgroundColor(pageColor)
        }
        val scroll = ScrollView(this).apply { isFillViewport = true; addView(page) }
        page.addView(label("ارزیابی عملکرد واقعی سیگنال‌های خرید", 21, true, Gravity.CENTER))
        page.addView(label(
            "مبنای ارزیابی، قیمت پایانی روزانه است. اگر قیمت پایانی به سطح ورود یا خروج برسد، سفارش فرضی در همان سطح انجام‌شده محسوب می‌شود. سرمایه هر سیگنال ۱۰ واحد فرضی است: ۵ واحد برای هر ورود. در فروش اول نصف مقدار خریداری‌شده و در فروش دوم باقی‌مانده فروخته می‌شود. سود و زیان ناخالص و پیش از کارمزد و لغزش قیمت است.",
            12, false
        ))
        page.addView(label(
            "تاریخچه High/Low درون‌روزی در این ارزیابی استفاده نمی‌شود؛ بنابراین لمس درون‌روزی ادعا نمی‌شود. در افق‌های ناقص، آخرین قیمت پایانی موجود مبنای ارزش‌گذاری است. اگر هنگام اجرای تحلیل، وضعیت صندوق به نامزد بررسی فروش/خروج تغییر کند، خروج اضطراری فقط در صورت وجود قیمت پایانی همان روز ثبت می‌شود و باقی‌مانده موقعیت در همان قیمت فروخته‌شده فرض می‌شود.",
            12, false
        ))

        val signals = FundSignalTrackerStore(this).all().sortedByDescending { it.signalDate }
        if (signals.isEmpty()) {
            page.addView(card().apply {
                addView(label("هنوز سیگنال خریدی برای ارزیابی ثبت نشده است.", 15, true))
                addView(label("پس از دریافت داده خودکار و اجرای تحلیل، نامزدهای خرید دارای سطوح معتبر در این صفحه ثبت می‌شوند.", 12, false))
            })
        } else {
            val history = GoldFundHistoryStore(this)
            signals.forEachIndexed { index, s ->
                val observations = history.closingObservationsAfter(s.insCode, s.signalDate, 10)
                val outcomes = FundSignalEvaluator.evaluate(s, observations)
                val latest = outcomes.last()
                val c = card()
                c.addView(label("${index + 1}. ${s.fundName}", 16, true))
                c.addView(label("تاریخ سیگنال: ${PersianDisplayFormat.dateText(s.signalDate)} | قیمت زمان سیگنال: ${fmtPrice(s.signalPrice)} تومان", 12, false))
                c.addView(label("ورود اول: ${fmtPrice(s.entry1)} — ${level(latest.entry1Date, observations.isNotEmpty())}", 12, true))
                c.addView(label("ورود دوم: ${fmtPrice(s.entry2)} — ${level(latest.entry2Date, observations.isNotEmpty())}", 12, true))
                c.addView(label("حد ضرر: ${fmtPrice(s.stopLoss)} — ${level(latest.stopDate, observations.isNotEmpty())}", 12, true))
                c.addView(label("فروش اول: ${fmtPrice(s.target1)} — ${level(latest.target1Date, observations.isNotEmpty())}", 12, true))
                c.addView(label("فروش دوم: ${fmtPrice(s.target2)} — ${level(latest.target2Date, observations.isNotEmpty())}", 12, true))
                c.addView(label(
                    "خروج اضطراری / تغییر روند: ${s.emergencyExitDate?.let { "صادر شد: ${PersianDisplayFormat.dateText(it)}" } ?: "فعلاً فعال نشده"}",
                    12, true
                ))
                c.addView(label("برآیند در افق‌های ارزیابی", 14, true))
                outcomes.forEach { o ->
                    val text = if (o.profitUnits == null || o.returnPercent == null) {
                        "${o.horizon} روزه: داده موجود نیست"
                    } else {
                        val suffix = if (o.observedDays < o.horizon)
                            " (آخرین داده: روز ${o.observedDays} از ${o.horizon})" else ""
                        "${o.horizon} روزه${suffix}: ${signed(o.profitUnits)} واحد | ${signed(o.returnPercent)}٪ | ${o.status}"
                    }
                    c.addView(label(text, 12, true).apply {
                        setTextColor(when {
                            o.profitUnits == null -> muted
                            o.profitUnits > 0.0000001 -> green
                            o.profitUnits < -0.0000001 -> red
                            else -> ink
                        })
                    })
                }
                c.addView(label(
                    "درصد بازده بر مبنای کل ۱۰ واحد سرمایه تخصیص‌یافته محاسبه شده است؛ وجه استفاده‌نشده نقد باقی می‌ماند.",
                    11, false
                ))
                page.addView(c)
            }
        }
        page.addView(Button(this).apply { text = "بازگشت"; isAllCaps = false; setOnClickListener { finish() } }, matchWrap())
        setContentView(scroll)
    }

    private fun level(date: String?, hasHistory: Boolean): String = when {
        date != null -> "فعال شد: ${PersianDisplayFormat.dateText(date)}"
        !hasHistory -> "داده‌ای برای بررسی موجود نیست"
        else -> "تا آخرین داده، فعلاً فعال نشده"
    }
    private fun fmtPrice(v: Double) = NumberFormat.getNumberInstance(Locale("fa", "IR"))
        .apply { maximumFractionDigits = 0; minimumFractionDigits = 0 }.format(v)
    private fun signed(v: Double) = (if (v > 0.0000001) "+" else "") + fmt(v)
    private fun fmt(v: Double) = NumberFormat.getNumberInstance(Locale("fa", "IR"))
        .apply { maximumFractionDigits = 3; minimumFractionDigits = 0 }.format(v)
    private fun label(v: String, size: Int, bold: Boolean, gravityValue: Int = Gravity.START) =
        TextView(this).apply {
            text = v; textSize = size.toFloat(); setTextColor(ink); gravity = gravityValue
            if (bold) typeface = Typeface.DEFAULT_BOLD
            setPadding(0, dp(3), 0, dp(4))
        }
    private fun card() = LinearLayout(this).apply {
        orientation = LinearLayout.VERTICAL
        setPadding(dp(14), dp(12), dp(14), dp(12))
        setBackgroundColor(Color.WHITE)
        layoutParams = matchWrap()
    }
    private fun matchWrap() = LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT
    ).apply { bottomMargin = dp(9) }
    private fun dp(v: Int) = (v * resources.displayMetrics.density).toInt()
}


/** Converts Gregorian date tokens to the Persian calendar for display only.
 * Stored dates remain Gregorian YYYYMMDD for history matching and calculations.
 */
internal object PersianDisplayFormat {
    private val datePattern = Regex("(?<!\\d)(\\d{4})[-/]?(\\d{2})[-/]?(\\d{2})(?!\\d)")
    private val digits = NumberFormat.getIntegerInstance(Locale("fa", "IR")).apply { isGroupingUsed = false }

    fun dateText(value: String): String = datePattern.replace(value) { match ->
        try {
            val year = match.groupValues[1].toInt()
            val month = match.groupValues[2].toInt()
            val day = match.groupValues[3].toInt()
            val gregorian = java.util.GregorianCalendar(
                java.util.TimeZone.getTimeZone("UTC"), Locale.US
            ).apply {
                isLenient = false
                clear()
                set(year, month - 1, day, 12, 0, 0)
            }
            val gy = gregorian.get(java.util.Calendar.YEAR)
            val gm = gregorian.get(java.util.Calendar.MONTH) + 1
            val gd = gregorian.get(java.util.Calendar.DAY_OF_MONTH)
            val gMonthDays = intArrayOf(0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334)
            val gy2 = if (gm > 2) gy + 1 else gy
            var days = 355666 + 365 * gy +
                (gy2 + 3) / 4 - (gy2 + 99) / 100 + (gy2 + 399) / 400 +
                gMonthDays[gm - 1] + gd
            var jy = -1595 + 33 * (days / 12053)
            days %= 12053
            jy += 4 * (days / 1461)
            days %= 1461
            if (days > 365) {
                jy += (days - 1) / 365
                days = (days - 1) % 365
            }
            val jm: Int
            val jd: Int
            if (days < 186) {
                jm = 1 + days / 31
                jd = 1 + days % 31
            } else {
                jm = 7 + (days - 186) / 30
                jd = 1 + (days - 186) % 30
            }
            "${digits.format(jy)}/" +
                "${digits.format(jm).padStart(2, '۰')}/" +
                "${digits.format(jd).padStart(2, '۰')}"
        } catch (_: Exception) {
            match.value
        }
    }
}
