package com.example.investmentdecision

import android.app.Activity
import android.os.Bundle
import android.graphics.Color
import android.graphics.Typeface
import android.view.Gravity
import android.view.View
import android.view.ViewGroup
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import org.json.JSONArray
import org.json.JSONObject
import org.jsoup.Jsoup
import java.net.HttpURLConnection
import java.net.URL
import java.text.NumberFormat
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone
import java.util.concurrent.Callable
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit

/**
 * Read-only first stage of automatic gold-fund market data.
 *
 * TSETMC CDN endpoints are community-documented and not an official,
 * versioned public API. Missing fields are intentionally left unavailable.
 */
class GoldFundAutoDataActivity : Activity() {

    private data class Quote(
        val symbol: String,
        val name: String,
        val insCode: String,
        val date: String,
        val marketPriceToman: Double?,
        val navToman: Double?,
        val tradeValueToman: Double?,
        val netRealFlowToman: Double?,
        val spreadPercent: Double?,
        val return5: Double?,
        val return15: Double?,
        val return30: Double?,
        val premiumPercentile60: Double?,
        val pairedHistoryCount: Int,
        val historyStatus: String,
        val buyerSellerPowerRatio: Double? = null,
        val orderBookImbalancePercent: Double? = null,
        val intradayTradeCount: Int? = null,
        val intradayVwapToman: Double? = null
    )

    private lateinit var status: TextView
    private lateinit var results: LinearLayout
    private val ink = Color.rgb(30, 41, 59)
    private val muted = Color.rgb(100, 116, 139)
    private val blue = Color.rgb(21, 101, 192)
    private val pageColor = Color.rgb(243, 246, 250)
    private val cachePrefs by lazy { getSharedPreferences("tsetmc_fund_cache", MODE_PRIVATE) }

    // 29 TSETMC gold-fund tickers that the 2026-11-27 probe matched to
    // Bourseeye pages with at least 60 valid paired close/NAV observations.
    // The remaining two of 31 valid Bourseeye pages had no safe TSETMC match.
    private val verifiedGoldSymbols = listOf(
        "عیار", "مثقال", "كهربا", "گنج", "گوهر", "ريتون", "امرالد",
        "آلتون", "گلدا", "رز ترنج", "زمرد", "آتش", "جواهر", "جام طلا",
        "زرفام", "زروان", "ليان", "درخشان", "ناب", "تابش", "نفيس",
        "زرگر", "قيراط", "رزگلد", "هميان", "ميراث", "گلديس", "درنا",
        "نگين فارس"
    ).map { normalizeFundName(it) }.toSet()

    // Exact TSETMC-symbol -> Bourseeye fund IDs, independently checked by the
    // 2026-11-27 probe. This avoids fragile fuzzy matching for abbreviated names.
    private val verifiedBourseeyeIdsBySymbol = mapOf(
        "عیار" to "1521", "مثقال" to "1058", "کهربا" to "1281",
        "گنج" to "1370", "گوهر" to "1264", "ریتون" to "1273",
        "امرالد" to "1421", "آلتون" to "1525", "گلدا" to "1424",
        "رزترنج" to "1208", "زمرد" to "1278", "آتش" to "1318",
        "جواهر" to "984", "جامطلا" to "1365", "زرفام" to "1105",
        "زروان" to "1382", "لیان" to "1422", "درخشان" to "1338",
        "ناب" to "1355", "تابش" to "1291", "نفیس" to "998",
        "زرگر" to "1360", "قیراط" to "1002", "رزگلد" to "1244",
        "همیان" to "1161", "میراث" to "1375", "گلدیس" to "1311",
        "درنا" to "1336", "نگینفارس" to "1371"
    ).mapKeys { normalizeFundName(it.key) }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = pageColor
        window.navigationBarColor = pageColor
        window.decorView.systemUiVisibility =
            View.SYSTEM_UI_FLAG_LIGHT_STATUS_BAR or View.SYSTEM_UI_FLAG_LIGHT_NAVIGATION_BAR

        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(16), dp(16), dp(16), dp(24))
            setBackgroundColor(pageColor)
        }
        val scroll = ScrollView(this).apply {
            isFillViewport = true
            addView(page)
        }

        page.addView(text("دریافت خودکار اطلاعات صندوق‌های کالایی", 21, true, Gravity.CENTER))
        page.addView(text(
            "منبع مرحله اول: داده‌های بازار TSETMC. قیمت و ارزش معاملات از ریال به تومان تبدیل می‌شوند.",
            13, false
        ))
        page.addView(text(
            "بازده NAV و درصدک حباب ۶۰روزه فقط وقتی نمایش داده می‌شوند که تاریخچه همان صندوق معتبر و کافی باشد؛ داده ناموجود به‌جای صفر، «داده پیدا نشد» می‌ماند. خالص خرید حقیقی معاملات ثانویه با ورود وجه صدور/ابطال صندوق متفاوت است. برای رتبه‌بندی خودکار، به صفحه قبل برگرد و «تحلیل خودکار صندوق‌های دارای داده کامل» را بزن.",
            13, true
        ))

        val refresh = Button(this).apply {
            text = "دریافت / به‌روزرسانی اطلاعات"
            isAllCaps = false
            textSize = 15f
            setTextColor(Color.WHITE)
            setBackgroundColor(blue)
            setOnClickListener { loadData() }
        }
        page.addView(refresh, matchWrap())

        status = text("برای دریافت اطلاعات، دکمه بالا را بزن.", 13, true)
        page.addView(status)
        results = LinearLayout(this).apply { orientation = LinearLayout.VERTICAL }
        page.addView(results)

        page.addView(Button(this).apply {
            text = "بازگشت"
            isAllCaps = false
            setOnClickListener { finish() }
        }, matchWrap())

        setContentView(scroll)
    }

    private fun loadData() {
        status.text = "در حال اتصال به TSETMC و دریافت فهرست صندوق‌ها..."
        results.removeAllViews()

        Thread {
            try {
                val listJson = getJson(
                    "https://cdn.tsetmc.com/api/ClosingPrice/GetTradeTop/CommodityFund/0/9999"
                )
                val rows = findArray(listJson, setOf("tradeTop", "funds"))
                if (rows.length() == 0) {
                    throw IllegalStateException("فهرست صندوق‌های کالایی خالی است.")
                }

                val candidates = mutableListOf<Triple<String, String, String>>()
                for (i in 0 until rows.length()) {
                    val item = rows.optJSONObject(i) ?: continue
                    val instrument = item.optJSONObject("instrument") ?: item
                    val code = firstString(instrument, "insCode", "inscode")
                        ?: firstString(item, "insCode", "inscode")
                        ?: continue
                    val symbol = firstString(instrument, "lVal18AFC", "symbol")
                        ?: firstString(item, "lVal18AFC", "symbol")
                        ?: code
                    val name = firstString(instrument, "lVal30", "name")
                        ?: firstString(item, "lVal30", "name")
                        ?: symbol
                    // GetTradeTop/CommodityFund also includes silver and other
                    // commodity ETFs. Keep this gold-only screen from presenting
                    // silver instruments as gold funds.
                    // Only expose the 31 funds with validated paired history.
                    if (normalizeFundName(symbol) !in verifiedGoldSymbols) continue
                    if (candidates.none { it.third == code }) {
                        candidates.add(Triple(symbol, name, code))
                    }
                }

                if (candidates.isEmpty()) {
                    throw IllegalStateException("فهرست دریافت شد، اما نماد و کد قابل‌استفاده در پاسخ پیدا نشد.")
                }

                // Limit parallel requests to avoid overloading the public market-data endpoint.
                val pool = Executors.newFixedThreadPool(4)
                val quotes = try {
                    val tasks = candidates.map { item ->
                        Callable {
                            try {
                                fetchQuote(item.first, item.second, item.third)
                            } catch (e: Exception) {
                                // Keep this fund in the result list; unavailable fields remain null.
                                Quote(
                                    symbol = item.first,
                                    name = item.second,
                                    insCode = item.third,
                                    date = "داده پیدا نشد",
                                    marketPriceToman = null,
                                    navToman = null,
                                    tradeValueToman = null,
                                    netRealFlowToman = null,
                                    spreadPercent = null,
                                    return5 = null,
                                    return15 = null,
                                    return30 = null,
                                    premiumPercentile60 = null,
                                    pairedHistoryCount = 0,
                                    historyStatus = "داده پیدا نشد: ${e.message ?: "خطای دریافت اطلاعات"}"
                                )
                            }
                        }
                    }
                    // Do not apply a global timeout that silently drops slow funds.
                    // Each HTTP request already has connect/read timeouts; each task
                    // returns a placeholder Quote if its own fetch fails.
                    pool.invokeAll(tasks)
                        .mapIndexed { index, future ->
                            try {
                                future.get()
                            } catch (e: Exception) {
                                // Defensive fallback: preserve the corresponding fund row.
                                val item = candidates[index]
                                Quote(
                                    symbol = item.first,
                                    name = item.second,
                                    insCode = item.third,
                                    date = "داده پیدا نشد",
                                    marketPriceToman = null,
                                    navToman = null,
                                    tradeValueToman = null,
                                    netRealFlowToman = null,
                                    spreadPercent = null,
                                    return5 = null,
                                    return15 = null,
                                    return30 = null,
                                    premiumPercentile60 = null,
                                    pairedHistoryCount = 0,
                                    historyStatus = "داده پیدا نشد: خطای پردازش دریافت"
                                )
                            }
                        }
                } finally {
                    pool.shutdownNow()
                }

                runOnUiThread {
                    results.removeAllViews()
                    if (quotes.isEmpty()) {
                        showCachedData("فهرست صندوق‌ها دریافت شد، اما اطلاعات قیمت جدیدی قابل‌خواندن نبود.")
                    } else {
                        val orderedQuotes = quotes.sortedBy { it.symbol }
                        saveCachedQuotes(orderedQuotes)
                        val marketDate = orderedQuotes.mapNotNull { dateKey(it.date) }.maxOrNull()
                        val today = tehranTodayKey()
                        status.text = if (marketDate != null && marketDate < today) {
                            "بازار امروز معامله جدیدی ثبت نکرده یا داده جدید منتشر نشده است. آخرین تاریخ داده: ${PersianDisplayFormat.dateText(marketDate)}. تعداد نمادها: ${candidates.size} | دریافت‌شده: ${quotes.size}"
                        } else {
                            "اطلاعات بازار دریافت شد. تعداد نمادهای شناسایی‌شده: ${candidates.size} | دریافت‌شده: ${quotes.size}"
                        }
                        orderedQuotes.forEach { addQuoteCard(it) }
                        if (quotes.size < candidates.size) {
                            results.addView(text(
                                "توجه: برای بعضی نمادها پاسخ کامل دریافت نشد؛ تعداد نمادهای ناموفق: ${candidates.size - quotes.size}.",
                                12, false
                            ))
                        }
                    }
                }
            } catch (e: Exception) {
                runOnUiThread {
                    showCachedData("دریافت اطلاعات جدید ناموفق بود: ${e.message ?: "خطای ارتباط"}.")
                    Toast.makeText(this, "در صورت وجود، آخرین اطلاعات ذخیره‌شده نمایش داده شد.", Toast.LENGTH_LONG).show()
                }
            }
        }.start()
    }

    private fun fetchQuote(symbol: String, name: String, insCode: String): Quote {
        val snapshot = getJson(
            "https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceInfo/$insCode"
        )
        val priceObject = findObject(snapshot, "closingPriceInfo") ?: snapshot
        val marketPrice = firstNumber(priceObject, "pDrCotVal", "pClosing")
            ?.takeIf { it > 0.0 }?.div(10.0)
        val dailyHistory = try {
            val historyRoot = getJson("https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/$insCode/5")
            findArray(historyRoot, setOf("closingPriceDaily"))
        } catch (_: Exception) { JSONArray() }
        val latestDaily = (0 until dailyHistory.length())
            .mapNotNull { dailyHistory.optJSONObject(it) }
            .maxByOrNull { firstNumber(it, "dEven") ?: 0.0 }
        // qTotCap is total traded value in the TSETMC daily-price response (Rial).
        val tradeValue = latestDaily?.let { firstNumber(it, "qTotCap") }
            ?.takeIf { it >= 0.0 }?.div(10.0)
        val date = buildDate(
            firstNumber(priceObject, "dEven")?.toLong(),
            firstNumber(priceObject, "hEven")?.toLong()
        )

        val nav = try {
            val etfJson = getJson(
                "https://cdn.tsetmc.com/api/Fund/GetETFByInsCode/$insCode"
            )
            val etf = findObject(etfJson, "etf") ?: etfJson
            firstNumber(etf, "pRedTran")?.takeIf { it > 0.0 }?.div(10.0)
        } catch (_: Exception) {
            null
        }

        val netRealFlow = try {
            val flowRoot = getJson("https://cdn.tsetmc.com/api/ClientType/GetClientTypeHistory/$insCode")
            val flowRows = findArray(flowRoot, setOf("clientType"))
            val latestFlow = (0 until flowRows.length())
                .mapNotNull { flowRows.optJSONObject(it) }
                .maxByOrNull { firstNumberIgnoreCase(it, "recDate", "dEven", "date") ?: 0.0 }
            val flowObject = latestFlow ?: run {
                val snapshotRoot = getJson("https://cdn.tsetmc.com/api/ClientType/GetClientType/$insCode/1/0")
                findObject(snapshotRoot, "clientType") ?: snapshotRoot
            }
            val buy = firstNumberIgnoreCase(flowObject, "buy_I_Value")
            val sell = firstNumberIgnoreCase(flowObject, "sell_I_Value")
            if (buy != null && sell != null) (buy - sell) / 10.0 else null
        } catch (_: Exception) { null }

        val buyerSellerPower = try {
            val source = flowObjectForPower(insCode)
            val buyVolume = firstNumberIgnoreCase(source, "buy_I_Volume")
            val buyCount = firstNumberIgnoreCase(source, "buy_I_Count")
            val sellVolume = firstNumberIgnoreCase(source, "sell_I_Volume")
            val sellCount = firstNumberIgnoreCase(source, "sell_I_Count")
            if (buyVolume != null && buyCount != null && sellVolume != null && sellCount != null &&
                buyCount > 0.0 && sellCount > 0.0 && sellVolume > 0.0) {
                (buyVolume / buyCount) / (sellVolume / sellCount)
            } else null
        } catch (_: Exception) { null }

        val orderBookImbalance = try {
            val root = getJson("https://cdn.tsetmc.com/api/BestLimits/$insCode")
            val levels = findArray(root, setOf("bestLimits"))
            var bidVolume = 0.0
            var askVolume = 0.0
            for (i in 0 until levels.length()) {
                val level = levels.optJSONObject(i) ?: continue
                bidVolume += firstNumberIgnoreCase(level, "qTitMeDem") ?: 0.0
                askVolume += firstNumberIgnoreCase(level, "qTitMeOf") ?: 0.0
            }
            val total = bidVolume + askVolume
            if (total > 0.0) (bidVolume - askVolume) / total * 100.0 else null
        } catch (_: Exception) { null }

        val intraday = try {
            val root = getJson("https://cdn.tsetmc.com/api/Trade/GetTrade/$insCode")
            val trades = findArray(root, setOf("trade", "tradeHistory"))
            var volume = 0.0
            var value = 0.0
            var count = 0
            for (i in 0 until trades.length()) {
                val trade = trades.optJSONObject(i) ?: continue
                val price = firstNumberIgnoreCase(trade, "pTran") ?: continue
                val qty = firstNumberIgnoreCase(trade, "qTitTran") ?: continue
                if (price > 0.0 && qty > 0.0) {
                    value += price * qty
                    volume += qty
                    count++
                }
            }
            if (count > 0 && volume > 0.0) Pair(count, value / volume / 10.0) else null
        } catch (_: Exception) { null }

        val spread = try {
            fun calculateSpread(levels: JSONArray, latestSnapshotOnly: Boolean): Double? {
                if (levels.length() == 0) return null
                val rows = (0 until levels.length()).mapNotNull { levels.optJSONObject(it) }
                val selected = if (latestSnapshotOnly) {
                    val latestTime = rows.mapNotNull { firstNumberIgnoreCase(it, "hEven") }.maxOrNull()
                    if (latestTime == null) rows else rows.filter {
                        firstNumberIgnoreCase(it, "hEven") == latestTime
                    }
                } else rows
                var bid = 0.0
                var ask = 0.0
                selected.forEach { level ->
                    val demand = firstNumberIgnoreCase(level, "pMeDem", "pd", "bestBuyPrice") ?: 0.0
                    val offer = firstNumberIgnoreCase(level, "pMeOf", "po", "bestSellPrice") ?: 0.0
                    if (demand > 0.0 && (bid == 0.0 || demand > bid)) bid = demand
                    if (offer > 0.0 && (ask == 0.0 || offer < ask)) ask = offer
                }
                return if (bid > 0.0 && ask > 0.0 && ask >= bid) {
                    ((ask - bid) / ((ask + bid) / 2.0)) * 100.0
                } else null
            }

            val liveRoot = getJson("https://cdn.tsetmc.com/api/BestLimits/$insCode")
            val liveRows = findArray(liveRoot, setOf("bestLimits"))
            val liveSpread = calculateSpread(liveRows, false)
            if (liveSpread != null) liveSpread else {
                // Outside market hours BestLimits is often empty. Use the last
                // available trading day's final historical order-book snapshot.
                val lastTradeDate = firstNumber(priceObject, "dEven")?.toLong()
                if (lastTradeDate == null) null else {
                    val historyRoot = getJson(
                        "https://cdn.tsetmc.com/api/BestLimits/$insCode/$lastTradeDate"
                    )
                    val historyRows = findArray(historyRoot, setOf("bestLimitsHistory"))
                    calculateSpread(historyRows, true)
                }
            }
        } catch (_: Exception) {
            null
        }

        val historyMetrics = try {
            fetchAndStoreHistory(insCode, name, symbol)
        } catch (e: Exception) {
            HistoryMetrics(null, null, null, null, 0, "خطای تاریخچه: ${e.message ?: "نامشخص"}")
        }
        return Quote(
            symbol, name, insCode, date, marketPrice, nav, tradeValue, netRealFlow, spread,
            historyMetrics.return5, historyMetrics.return15, historyMetrics.return30,
            historyMetrics.percentile60, historyMetrics.pairedCount, historyMetrics.status,
            buyerSellerPower, orderBookImbalance, intraday?.first, intraday?.second
        )
    }

    private fun flowObjectForPower(insCode: String): JSONObject {
        val root = getJson("https://cdn.tsetmc.com/api/ClientType/GetClientType/$insCode/1/0")
        return findObject(root, "clientType") ?: root
    }

    private data class HistoryMetrics(
        val return5: Double?,
        val return15: Double?,
        val return30: Double?,
        val percentile60: Double?,
        val pairedCount: Int,
        val status: String
    )

    private fun fetchAndStoreHistory(insCode: String, fundName: String, symbol: String): HistoryMetrics {
        val historyStore = GoldFundHistoryStore(this)
        // Some instruments return HTTP 400 from TSETMC's daily-history endpoint.
        // Continue with the independent Bourseeye history fallback instead of
        // aborting the entire fund's history calculation.
        var priceHistoryError: String? = null
        val priceRows = try {
            // Keep enough rolling history for the 60-session bubble percentile,
            // 20-session liquidity rank and subsequent forward evaluation.
            val priceRoot = getJson("https://cdn.tsetmc.com/api/ClosingPrice/GetClosingPriceDailyList/$insCode/180")
            findArray(priceRoot, setOf("closingPriceDaily"))
        } catch (e: Exception) {
            priceHistoryError = e.message ?: "خطای دریافت تاریخچه قیمت TSETMC"
            JSONArray()
        }

        data class DailyMarketBar(
            val close: Double,
            val high: Double?,
            val low: Double?,
            val tradedValue: Double?
        )
        val prices = mutableMapOf<String, DailyMarketBar>()
        for (i in 0 until priceRows.length()) {
            val row = priceRows.optJSONObject(i) ?: continue
            val day = firstNumber(row, "dEven")?.toLong()?.toString() ?: continue
            val close = firstNumber(row, "pClosing")?.takeIf { it > 0.0 }?.div(10.0) ?: continue
            val high = firstNumber(row, "pMax")?.takeIf { it > 0.0 }?.div(10.0)
            val low = firstNumber(row, "pMin")?.takeIf { it > 0.0 }?.div(10.0)
            val tradedValue = firstNumber(row, "qTotCap")?.takeIf { it >= 0.0 }?.div(10.0)
            prices[day] = DailyMarketBar(close, high, low, tradedValue)
        }

        // Refresh the fund registry on every run; a permanently cached registry can become stale.
        val downloadedRegistry = try {
            findArray(
                getJson("https://cdn.tsetmc.com/api/Fund/GetFunds/5"),
                setOf("funds", "fund", "items")
            )
        } catch (_: Exception) {
            JSONArray()
        }
        val registry = if (downloadedRegistry.length() > 0) {
            cachePrefs.edit().putString("commodity_funds_registry", downloadedRegistry.toString()).apply()
            downloadedRegistry
        } else {
            val cached = cachePrefs.getString("commodity_funds_registry", null)
            if (cached != null) JSONArray(cached) else JSONArray()
        }
        val wanted = setOf(normalizeFundName(fundName), normalizeFundName(symbol))
            .filter { it.isNotBlank() }.toSet()
        // Prefer the registry's exact symbol/name fields, then use a conservative
        // token match. This handles Persian/Arabic spelling and punctuation variants
        // without silently selecting a different fund.
        var registrationNumber: String? = null
        var bestRegistryScore = 0
        var registryTie = false
        for (i in 0 until registry.length()) {
            val row = registry.optJSONObject(i) ?: continue
            val candidateNames = listOf(
                "mfName", "FundName", "fundName", "name", "lVal18AFC", "symbol",
                "Symbol", "title", "Title", "shortName"
            ).mapNotNull { firstString(row, it) }.map { normalizeFundName(it) }.filter { it.isNotBlank() }
            val score = candidateNames.maxOfOrNull { candidate ->
                when {
                    candidate in wanted -> 100
                    wanted.any { it.length >= 4 && (candidate.contains(it) || it.contains(candidate)) } -> 85
                    else -> {
                        val candidateTokens = candidate.split(Regex("[^\\p{L}\\p{N}]+"))
                            .filter { it.length >= 3 }.toSet()
                        val wantedTokens = wanted.flatMap {
                            it.split(Regex("[^\\p{L}\\p{N}]+")).filter { token -> token.length >= 3 }
                        }.toSet()
                        if (candidateTokens.isEmpty() || wantedTokens.isEmpty()) 0
                        else candidateTokens.intersect(wantedTokens).size * 100 / wantedTokens.size
                    }
                }
            } ?: 0
            val regNo = firstString(row, "regNo", "RegistrationNumber", "registrationNumber", "registrationNo")
            if (regNo != null && score > bestRegistryScore) {
                registrationNumber = regNo
                bestRegistryScore = score
                registryTie = false
            } else if (regNo != null && score == bestRegistryScore && score > 0 && regNo != registrationNumber) {
                registryTie = true
            }
        }
        if (bestRegistryScore < 85 || registryTie) registrationNumber = null

        val navByDate = mutableMapOf<String, Double>()
        if (registrationNumber != null) {
            // A fund-specific TSETMC detail request can return HTTP 400 even when
            // the fund's Bourseeye history is available. Isolate this source failure.
            val stats = try {
                val detailRoot = getJson("https://cdn.tsetmc.com/api/Fund/GetFundInDetail/$registrationNumber")
                findArray(detailRoot, setOf("Stats", "stats", "fundStats"))
            } catch (_: Exception) {
                JSONArray()
            }
            for (i in 0 until stats.length()) {
                val row = stats.optJSONObject(i) ?: continue
                val rawDate = firstString(row, "UpdateGregorianDate", "updateGregorianDate", "date", "dEven")
                    ?: firstNumber(row, "dEven")?.toLong()?.toString() ?: continue
                val day = normalizeHistoryDate(rawDate) ?: continue
                val navValue = firstNumber(row, "RedemptionNAV", "redemptionNAV", "pRedTran", "nav")
                    ?.takeIf { it > 0.0 }?.div(10.0) ?: continue
                navByDate[day] = navValue
            }
        }

        // Never replace a previously stored NAV with null when a source date is absent.
        // Preserve every valid closing price even when NAV is unavailable for
        // that date. Technical entry/stop/target levels need price history only;
        // premium percentile and paired-history metrics still require both values.
        prices.forEach { (day, bar) ->
            historyStore.upsert(
                insCode = insCode,
                date = day,
                closeToman = bar.close,
                navToman = navByDate[day],
                highToman = bar.high,
                lowToman = bar.low,
                tradeValueToman = bar.tradedValue
            )
        }

        // TSETMC NAV history often has fewer than 60 matching observations.
        // Fill/refresh from Bourseeye's independently verified historical table.
        var bourseeyeSaved = 0
        try {
            bourseeyeSaved = fetchBourseeyeHistory(insCode, fundName, symbol, historyStore)
        } catch (_: Exception) {
            // Keep valid TSETMC/cache observations; missing source data stays missing.
        }

        val paired = historyStore.pairedObservationCount(insCode)
        val r5 = historyStore.navReturnPercent(insCode, 5)
        val r15 = historyStore.navReturnPercent(insCode, 15)
        val r30 = historyStore.navReturnPercent(insCode, 30)
        val percentile = historyStore.percentile60(insCode)
        val missingReturns = listOfNotNull(
            if (r5 == null) "بازده ۵روزه" else null,
            if (r15 == null) "بازده ۱۵روزه" else null,
            if (r30 == null) "بازده ۳۰روزه" else null,
            if (percentile == null) "درصدک ۶۰روزه" else null
        )
        val status = when {
            paired >= 60 && missingReturns.isEmpty() -> "تاریخچه قیمت و NAV کامل است"
            paired >= 60 -> "۶۰ روز تاریخچه جفت‌شده موجود است، اما ${missingReturns.joinToString("، ")} قابل محاسبه نیست"
            registrationNumber == null -> "کد ثبت صندوق در فهرست TSETMC پیدا نشد؛ نام/نماد تطبیق داده نشد"
            navByDate.isEmpty() -> "NAV تاریخی از پاسخ صندوق استخراج نشد"
            bourseeyeSaved > 0 -> "تاریخچه از Bourseeye به‌روزرسانی شد؛ $paired روز جفت‌شده"
            else -> "تاریخچه جفت‌شده $paired روز است؛ برای درصدک ۶۰روزه کافی نیست"
        }
        return HistoryMetrics(r5, r15, r30, percentile, paired, status)
    }

    /**
     * Bourseeye is used as the historical fallback because its public gold-fund
     * history pages expose daily adjusted NAV, redemption NAV and closing price.
     * Rows are stored under Jalali YYYYMMDD keys so lexical ordering remains chronological.
     */
    private fun fetchBourseeyeHistory(
        insCode: String,
        fundName: String,
        symbol: String,
        store: GoldFundHistoryStore
    ): Int {
        val listing = downloadHtml("https://bourseeye.com/funds/gold")
        val links = Jsoup.parse(listing, "https://bourseeye.com").select("a[href]")
        val wantedRaw = listOf(fundName, symbol).filter { it.isNotBlank() }
        val forcedId = verifiedBourseeyeIdsBySymbol[normalizeFundName(symbol)]
        val candidates = links.mapNotNull { a ->
            val href = a.absUrl("href")
            Regex("/funds/(\\d+)/([^/?#]+)").find(href) ?: return@mapNotNull null
            val rawLabel = a.text()
            val label = normalizeFundName(rawLabel)
            val score = wantedRaw.maxOfOrNull { raw ->
                val wanted = normalizeFundName(raw)
                when {
                    label == wanted -> 100
                    label.length >= 5 && wanted.length >= 5 &&
                        (label.contains(wanted) || wanted.contains(label)) -> 88
                    else -> {
                        // Tokenize original text: normalization removes separators.
                        val tokens = raw.split(Regex("[^\\p{L}\\p{N}]+"))
                            .map { normalizeFundName(it) }.filter { it.length >= 3 }.toSet()
                        val other = rawLabel.split(Regex("[^\\p{L}\\p{N}]+"))
                            .map { normalizeFundName(it) }.filter { it.length >= 3 }.toSet()
                        if (tokens.isEmpty()) 0
                        else (tokens.intersect(other).size * 100 / tokens.size)
                    }
                }
            } ?: 0
            Triple(href, rawLabel, score)
        }
        // Do not trust a single fuzzy match: fund names on the listing can be
        // abbreviated or duplicated. Try the strongest candidates and accept only
        // a page with a recognized history table and valid paired observations.
        val orderedCandidates = candidates
            .filter { candidate ->
                if (forcedId != null) {
                    Regex("/funds/(\\d+)/").find(candidate.first)?.groupValues?.getOrNull(1) == forcedId
                } else candidate.third >= 65
            }
            .distinctBy { it.first }
            .sortedByDescending { it.third }
        // Exact, probe-verified IDs bypass fuzzy matching. Any unmapped ticker
        // still uses conservative fuzzy matching and is rejected when ambiguous.
        if (orderedCandidates.isEmpty()) return 0
        if (forcedId == null) {
            val bestScore = orderedCandidates.first().third
            val secondBestScore = orderedCandidates.getOrNull(1)?.third ?: 0
            if (orderedCandidates.count { it.third == bestScore } != 1 ||
                bestScore - secondBestScore < 10) return 0
        }
        for (candidate in orderedCandidates.take(6)) {
            val historyUrl = candidate.first.trimEnd('/') + "/history"
            val html = try { downloadHtml(historyUrl) } catch (_: Exception) { continue }
            val doc = Jsoup.parse(html, historyUrl)
            // Some Bourseeye pages prepend an empty/chart row before the
            // actual history headings. Search the first rows instead of assuming
            // the first <tr> is the header.
            val tableAndHeader = doc.select("table").firstNotNullOfOrNull { t ->
                val rows = t.select("tr")
                val headerIndex = rows.indexOfFirst { row ->
                    val cells = row.select("th,td").map {
                        it.text().replace("\\u200c", " ").replace(Regex("\\s+"), " ").trim()
                    }
                    cells.size >= 3 && cells.any { it.contains("تاریخ") } &&
                        cells.any { it.contains("NAV تعدیل") || it.contains("NAV ابطال") } &&
                        cells.any { it.contains("قیمت پایانی") }
                }
                if (headerIndex >= 0) t to headerIndex else null
            } ?: continue
            val table = tableAndHeader.first
            val headerRowIndex = tableAndHeader.second
            val tableRows = table.select("tr")
            val header = tableRows[headerRowIndex].select("th,td").map {
                it.text().replace("\\u200c", " ").replace(Regex("\\s+"), " ").trim()
            }
            val dateIndex = header.indexOfFirst { it.contains("تاریخ") }
            val navIndex = header.indexOfFirst { it.contains("NAV تعدیل") }
                .takeIf { it >= 0 } ?: header.indexOfFirst { it.contains("NAV ابطال") }
            val closeIndex = header.indexOfFirst { it.contains("قیمت پایانی") }
            if (dateIndex < 0 || navIndex < 0 || closeIndex < 0) continue

            var saved = 0
            tableRows.drop(headerRowIndex + 1).forEach { row ->
                val cells = row.select("td,th").map { it.text().trim() }
                if (cells.size <= maxOf(dateIndex, navIndex, closeIndex)) return@forEach
                val dateKey = parseBourseeyeJalaliDate(cells[dateIndex]) ?: return@forEach
                val nav = parsePersianToman(cells[navIndex]) ?: return@forEach
                // NAV can be published on a day without exchange trading; keep it
                // for NAV returns even when that day's closing price is unavailable.
                val close = parsePersianToman(cells[closeIndex])
                if (nav > 0.0) {
                    store.upsert(insCode, dateKey, close, nav)
                    saved++
                }
            }
            if (saved > 0) return saved
        }
        return 0
    }

    private fun downloadHtml(address: String): String {
        val connection = (URL(address).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 15000
            readTimeout = 20000
            useCaches = false
            setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36")
            setRequestProperty("Accept", "text/html,application/xhtml+xml")
            setRequestProperty("Accept-Language", "fa-IR,fa;q=0.9,en;q=0.7")
        }
        try {
            val code = connection.responseCode
            if (code !in 200..299) throw IllegalStateException("Bourseeye HTTP $code")
            return connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
        } finally {
            connection.disconnect()
        }
    }

    private fun parsePersianToman(raw: String): Double? {
        val ascii = raw.mapNotNull { ch ->
            when (ch) {
                in '۰'..'۹' -> ('0'.code + ch.code - '۰'.code).toChar()
                in '٠'..'٩' -> ('0'.code + ch.code - '٠'.code).toChar()
                '٫' -> '.'
                // Persian/Arabic and Latin thousands separators must not split
                // a value such as ۴٬۱۳۰ into the incorrect number 4.
                '٬', ',' -> null
                '−', '－' -> '-'
                else -> ch
            }
        }.joinToString("")
            .replace(Regex("(?<=\\d)[\\s\\u00A0\\u202F](?=\\d)"), "")
        val number = Regex("-?[0-9]+(?:\\.[0-9]+)?").find(ascii)?.value?.toDoubleOrNull()
        return number?.takeIf { it.isFinite() && it > 0.0 }
    }

    private fun parseBourseeyeJalaliDate(raw: String): String? {
        val value = raw.map { ch ->
            when (ch) {
                in '۰'..'۹' -> ('0'.code + ch.code - '۰'.code).toChar()
                in '٠'..'٩' -> ('0'.code + ch.code - '٠'.code).toChar()
                else -> ch
            }
        }.joinToString("").trim()
        val match = Regex("(\\d{1,2})\\s+([\\p{L}]+)\\s+(\\d{4})").find(value) ?: return null
        val day = match.groupValues[1].toIntOrNull() ?: return null
        val monthName = match.groupValues[2]
        val year = match.groupValues[3].toIntOrNull() ?: return null
        val months = mapOf(
            "فروردین" to 1, "اردیبهشت" to 2, "خرداد" to 3, "تیر" to 4,
            "مرداد" to 5, "شهریور" to 6, "مهر" to 7, "آبان" to 8,
            "آذر" to 9, "دی" to 10, "بهمن" to 11, "اسفند" to 12
        )
        val month = months[monthName] ?: return null
        if (year !in 1300..1500 || day !in 1..31) return null
        // Convert Jalali to Gregorian before storing: TSETMC rows already use
        // Gregorian YYYYMMDD. Mixing calendar systems corrupts chronological returns.
        var jy = year - 979
        var days = 365 * jy + (jy / 33) * 8 + ((jy % 33) + 3) / 4 + 79
        days += if (month <= 6) (month - 1) * 31 + day - 1
                else 186 + (month - 7) * 30 + day - 1
        var gy = 1600 + 400 * (days / 146097)
        days %= 146097
        if (days > 36524) {
            gy += 100 * ((days - 1) / 36524)
            days = (days - 1) % 36524
            if (days >= 365) days++
        }
        gy += 4 * (days / 1461)
        days %= 1461
        if (days > 365) {
            gy += (days - 1) / 365
            days = (days - 1) % 365
        }
        var gd = days + 1
        val leap = gy % 4 == 0 && (gy % 100 != 0 || gy % 400 == 0)
        val monthLengths = intArrayOf(31, if (leap) 29 else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)
        var gm = 1
        while (gm <= 12 && gd > monthLengths[gm - 1]) {
            gd -= monthLengths[gm - 1]
            gm++
        }
        if (gm !in 1..12) return null
        return "%04d%02d%02d".format(Locale.ROOT, gy, gm, gd)
    }

    private fun isGoldFundSymbol(rawSymbol: String): Boolean {
        val symbol = normalizeFundName(rawSymbol)
        // Silver-fund tickers in TSETMC's mixed commodity-fund endpoint.
        // Exclude by instrument symbol, not fund-name similarity.
        val silverPrefixes = listOf("نقر", "سیلور", "سیمین")
        if (silverPrefixes.any { symbol.startsWith(it) }) return false
        // Non-gold precious-metal ticker.
        if (symbol == "پلاتا") return false
        return true
    }

    private fun normalizeFundName(value: String): String =
        value.trim()
            .replace("ي", "ی").replace("ى", "ی")
            .replace("ك", "ک")
            .replace("ۀ", "ه").replace("ة", "ه")
            .replace(Regex("[\\u200c\\u200f\\u200e\\u0640\\s]"), "")
            .replace(Regex("[^\\p{L}\\p{N}]"), "")
            .lowercase(Locale.ROOT)

    private fun normalizeHistoryDate(value: String): String? {
        // TSETMC dEven and Fund UpdateGregorianDate are Gregorian dates.
        // Normalize both sources to YYYYMMDD; converting one side to Jalali
        // prevents the NAV and closing-price histories from joining.
        val digits = value.trim().filter { it.isDigit() }
        if (digits.length < 8) return null
        val date = digits.take(8)
        val year = date.substring(0, 4).toIntOrNull() ?: return null
        val month = date.substring(4, 6).toIntOrNull() ?: return null
        val day = date.substring(6, 8).toIntOrNull() ?: return null
        if (year !in 1900..2200 || month !in 1..12 || day !in 1..31) return null
        return date
    }

    private fun getJson(address: String): JSONObject {
        val connection = (URL(address).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 10000
            readTimeout = 15000
            useCaches = false
            setRequestProperty("User-Agent", "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/120 Mobile Safari/537.36")
            setRequestProperty("Accept", "application/json")
        }
        try {
            val code = connection.responseCode
            if (code !in 200..299) throw IllegalStateException("HTTP $code")
            val body = connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            return JSONObject(body)
        } finally {
            connection.disconnect()
        }
    }

    private fun findArray(root: JSONObject, keys: Set<String>): JSONArray {
        for (key in keys) {
            val value = root.opt(key)
            if (value is JSONArray) return value
        }
        val names = root.keys()
        while (names.hasNext()) {
            val value = root.opt(names.next())
            if (value is JSONObject) {
                val nested = findArrayOrNull(value, keys)
                if (nested != null) return nested
            }
        }
        return JSONArray()
    }

    private fun findArrayOrNull(root: JSONObject, keys: Set<String>): JSONArray? {
        for (key in keys) {
            val value = root.opt(key)
            if (value is JSONArray) return value
        }
        val names = root.keys()
        while (names.hasNext()) {
            when (val value = root.opt(names.next())) {
                is JSONObject -> findArrayOrNull(value, keys)?.let { return it }
                is JSONArray -> {
                    for (i in 0 until value.length()) {
                        val child = value.optJSONObject(i) ?: continue
                        findArrayOrNull(child, keys)?.let { return it }
                    }
                }
            }
        }
        return null
    }

    private fun findArrayWithFields(root: JSONObject, fieldNames: Set<String>): JSONArray? {
        val normalized = fieldNames.map { it.lowercase(Locale.ROOT) }.toSet()
        val keys = root.keys()
        while (keys.hasNext()) {
            val value = root.opt(keys.next())
            when (value) {
                is JSONArray -> {
                    val hasMatchingRow = (0 until value.length()).any { index ->
                        val row = value.optJSONObject(index) ?: return@any false
                        val rowKeys = row.keys()
                        while (rowKeys.hasNext()) {
                            if (rowKeys.next().lowercase(Locale.ROOT) in normalized) return@any true
                        }
                        false
                    }
                    if (hasMatchingRow) return value
                    for (index in 0 until value.length()) {
                        val child = value.optJSONObject(index) ?: continue
                        findArrayWithFields(child, fieldNames)?.let { return it }
                    }
                }
                is JSONObject -> findArrayWithFields(value, fieldNames)?.let { return it }
            }
        }
        return null
    }

    private fun firstNumberIgnoreCase(obj: JSONObject, vararg keys: String): Double? {
        val wanted = keys.map { it.lowercase(Locale.ROOT) }.toSet()
        val iterator = obj.keys()
        while (iterator.hasNext()) {
            val key = iterator.next()
            if (key.lowercase(Locale.ROOT) !in wanted) continue
            val value = obj.opt(key)
            val number = when (value) {
                is Number -> value.toDouble()
                is String -> value.toDoubleOrNull()
                else -> null
            }
            if (number != null && number.isFinite()) return number
        }
        return null
    }

    private fun findObject(root: JSONObject, key: String): JSONObject? {
        val value = root.opt(key)
        if (value is JSONObject) return value
        if (value is JSONArray && value.length() > 0) return value.optJSONObject(0)
        return null
    }

    private fun firstString(obj: JSONObject, vararg keys: String): String? {
        for (key in keys) {
            val value = obj.opt(key)
            if (value != null && value != JSONObject.NULL) {
                val string = value.toString().trim()
                if (string.isNotEmpty() && string != "0") return string
            }
        }
        return null
    }

    private fun firstNumber(obj: JSONObject, vararg keys: String): Double? {
        for (key in keys) {
            val value = obj.opt(key)
            val number = when (value) {
                is Number -> value.toDouble()
                is String -> value.toDoubleOrNull()
                else -> null
            }
            if (number != null && number.isFinite()) return number
        }
        return null
    }

    private fun buildDate(day: Long?, time: Long?): String {
        if (day == null || day <= 0L) return "تاریخ در پاسخ موجود نیست"
        val timeText = time?.toString()?.padStart(6, '0')
        return if (timeText != null && timeText.length == 6) {
            "$day - ${timeText.substring(0, 2)}:${timeText.substring(2, 4)}"
        } else day.toString()
    }


    private fun saveCachedQuotes(quotes: List<Quote>) {
        val array = JSONArray()
        quotes.forEach { q ->
            array.put(JSONObject().apply {
                put("symbol", q.symbol)
                put("name", q.name)
                put("insCode", q.insCode)
                put("date", q.date)
                put("marketPriceToman", q.marketPriceToman ?: JSONObject.NULL)
                put("navToman", q.navToman ?: JSONObject.NULL)
                put("tradeValueToman", q.tradeValueToman ?: JSONObject.NULL)
                put("netRealFlowToman", q.netRealFlowToman ?: JSONObject.NULL)
                put("spreadPercent", q.spreadPercent ?: JSONObject.NULL)
                put("return5", q.return5 ?: JSONObject.NULL)
                put("return15", q.return15 ?: JSONObject.NULL)
                put("return30", q.return30 ?: JSONObject.NULL)
                put("premiumPercentile60", q.premiumPercentile60 ?: JSONObject.NULL)
                put("pairedHistoryCount", q.pairedHistoryCount)
                put("historyStatus", q.historyStatus)
                put("buyerSellerPowerRatio", q.buyerSellerPowerRatio ?: JSONObject.NULL)
                put("orderBookImbalancePercent", q.orderBookImbalancePercent ?: JSONObject.NULL)
                put("intradayTradeCount", q.intradayTradeCount ?: JSONObject.NULL)
                put("intradayVwapToman", q.intradayVwapToman ?: JSONObject.NULL)
            })
        }
        cachePrefs.edit().putString("last_quotes", array.toString())
            .putLong("saved_at", System.currentTimeMillis()).apply()
    }

    private fun loadCachedQuotes(): List<Quote> {
        val raw = cachePrefs.getString("last_quotes", null) ?: return emptyList()
        return try {
            val array = JSONArray(raw)
            (0 until array.length()).mapNotNull { i ->
                val o = array.optJSONObject(i) ?: return@mapNotNull null
                fun n(key: String): Double? =
                    if (o.isNull(key)) null else o.optDouble(key).takeIf { it.isFinite() }
                Quote(o.optString("symbol"), o.optString("name"), o.optString("insCode"),
                    o.optString("date"), n("marketPriceToman"), n("navToman"),
                    n("tradeValueToman"), n("netRealFlowToman"), n("spreadPercent"),
                    n("return5"), n("return15"), n("return30"), n("premiumPercentile60"),
                    o.optInt("pairedHistoryCount", 0), o.optString("historyStatus", "وضعیت تاریخچه نامشخص"),
                    n("buyerSellerPowerRatio"), n("orderBookImbalancePercent"),
                    if (o.isNull("intradayTradeCount")) null else o.optInt("intradayTradeCount"),
                    n("intradayVwapToman"))
            }
        } catch (_: Exception) { emptyList() }
    }

    private fun showCachedData(reason: String) {
        results.removeAllViews()
        val cached = loadCachedQuotes()
        if (cached.isEmpty()) {
            status.text = "$reason هیچ اطلاعات ذخیره‌شده‌ای برای نمایش وجود ندارد."
            return
        }
        val savedAt = cachePrefs.getLong("saved_at", 0L)
        val savedText = if (savedAt > 0L) SimpleDateFormat("yyyy/MM/dd HH:mm", Locale.US)
            .apply { timeZone = TimeZone.getTimeZone("Asia/Tehran") }.format(Date(savedAt))
            else "نامشخص"
        val latest = cached.mapNotNull { dateKey(it.date) }.maxOrNull() ?: "نامشخص"
        status.text = "$reason آخرین تاریخ داده: ${PersianDisplayFormat.dateText(latest)} | ذخیره روی گوشی: ${PersianDisplayFormat.dateText(savedText)} | تعداد صندوق‌ها: ${cached.size}. داده‌ها زنده نیستند."
        cached.sortedBy { it.symbol }.forEach { addQuoteCard(it) }
    }

    private fun dateKey(value: String): String? = Regex("\\d{8}").find(value)?.value

    private fun tehranTodayKey(): String =
        SimpleDateFormat("yyyyMMdd", Locale.US).apply {
            timeZone = TimeZone.getTimeZone("Asia/Tehran")
        }.format(Date())

    private fun addQuoteCard(q: Quote) {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(13), dp(11), dp(13), dp(11))
            setBackgroundColor(Color.WHITE)
        }
        card.addView(text("${q.symbol} | ${q.name}", 15, true))
        card.addView(text("زمان داده قیمت: ${PersianDisplayFormat.dateText(q.date)}", 11, false))
        card.addView(text("قیمت بازار: ${money(q.marketPriceToman)} تومان", 13, true))
        card.addView(text("NAV ابطال: ${money(q.navToman)} تومان", 13, false))
        val premium = if (q.marketPriceToman != null && q.navToman != null && q.navToman > 0.0) {
            "${fmt((q.marketPriceToman / q.navToman - 1.0) * 100.0)}٪"
        } else "داده پیدا نشد"
        card.addView(text("فاصله قیمت بازار از NAV: $premium", 12, false))
        card.addView(text("ارزش معاملات روز: ${money(q.tradeValueToman)} تومان", 12, false))
        card.addView(text("خالص خرید حقیقی: ${money(q.netRealFlowToman)} تومان (خرید حقیقی منهای فروش حقیقی)", 12, false))
        card.addView(text("اختلاف بهترین خرید و فروش: ${fmtOrMissing(q.spreadPercent)}٪", 12, false))
        card.addView(text("قدرت خریدار به فروشنده حقیقی (سرانه حجم): ${q.buyerSellerPowerRatio?.let { fmt(it) + " برابر" } ?: "داده پیدا نشد"}", 12, false))
        card.addView(text("عدم‌تعادل حجم ۵ سطح سفارش (خرید منهای فروش): ${q.orderBookImbalancePercent?.let { fmt(it) + "٪" } ?: "داده پیدا نشد"}", 12, false))
        card.addView(text("معاملات درون‌روزی: ${q.intradayTradeCount?.toString() ?: "داده پیدا نشد"} | VWAP: ${money(q.intradayVwapToman)} تومان", 12, false))
        card.addView(text(
            "بازده NAV در ۵/۱۵/۳۰ روز معاملاتی: ${fmtOrMissing(q.return5)}٪ / ${fmtOrMissing(q.return15)}٪ / ${fmtOrMissing(q.return30)}٪",
            12, true
        ))
        card.addView(text(
            "درصدک حباب ۶۰روزه: ${fmtOrMissing(q.premiumPercentile60)}٪ | تاریخچه جفت‌شده: ${q.pairedHistoryCount} روز",
            12, true
        ))
        card.addView(text("وضعیت تاریخچه: ${q.historyStatus}", 11, false))
        card.addView(text("توجه: خالص خرید حقیقی، اختلاف ارزش خرید و فروش حقیقی در معاملات ثانویه است و معادل ورود/خروج وجه نقد از صندوق از محل صدور و ابطال واحدها نیست.", 11, false))
        results.addView(card, matchWrap())
    }

    private fun money(value: Double?): String =
        if (value == null) "داده پیدا نشد" else NumberFormat.getNumberInstance(Locale("fa", "IR"))
            .apply { maximumFractionDigits = 0 }.format(value)

    private fun fmt(value: Double): String = NumberFormat.getNumberInstance(Locale("fa", "IR"))
        .apply { maximumFractionDigits = 2 }.format(value)

    private fun fmtOrMissing(value: Double?): String = value?.let { fmt(it) } ?: "داده پیدا نشد"

    private fun text(value: String, size: Int, bold: Boolean, gravityValue: Int = Gravity.START) =
        TextView(this).apply {
            text = value
            textSize = size.toFloat()
            setTextColor(if (bold) ink else muted)
            gravity = gravityValue
            if (bold) typeface = Typeface.DEFAULT_BOLD
            setPadding(0, dp(3), 0, dp(3))
        }

    private fun matchWrap() = LinearLayout.LayoutParams(
        ViewGroup.LayoutParams.MATCH_PARENT,
        ViewGroup.LayoutParams.WRAP_CONTENT
    ).apply { bottomMargin = dp(8) }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()
}
