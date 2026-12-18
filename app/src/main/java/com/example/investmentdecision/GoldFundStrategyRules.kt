package com.example.investmentdecision

/**
 * Exact, deterministic rules for the user's "bubble recovery + gold trend filter".
 * Observations must be sorted oldest-to-newest and represent exchange trading sessions.
 * Signals are evaluated after the session close; execution is not assumed at that close.
 */
internal object GoldFundStrategyRules {
    const val BUBBLE_PERCENTILE_MAX = 25.0
    const val NAV_RETURN_15D_MIN = 0.0
    const val PULLBACK_PERCENT = 1.5
    const val STOP_LOSS_PERCENT = 2.5
    const val FIRST_TARGET_PERCENT = 3.0
    const val FINAL_TARGET_PERCENT = 5.0
    const val ADD_ENTRY_BUBBLE_MAX = 35.0
    const val BUBBLE_EXIT_PERCENTILE = 70.0
    const val NAV_EXIT_PERCENT = -2.0
    const val MAX_HOLDING_SESSIONS = 7
    const val MAX_FUNDS = 3
    const val MAX_FUND_ALLOCATION_PERCENT = 20.0
    const val RISK_PER_TRADE_PERCENT = 0.5
    const val WEEKLY_LOSS_LIMIT_PERCENT = 3.0

    data class Bar(
        val date: String,
        val close: Double,
        val nav: Double?,
        val high: Double? = null,
        val low: Double? = null,
        val tradeValue: Double? = null
    )

    data class Signal(
        val date: String,
        val close: Double,
        val bubblePercentile60: Double,
        val navReturn15: Double,
        val recentThreeSessionHigh: Double,
        val reasons: List<String>
    )

    /**
     * The green-day/correction rule supplied by the user:
     * 1) today's close > yesterday's close;
     * 2) yesterday's close < the close before yesterday;
     * 3) yesterday is at least 1.5% below the highest close in the three
     *    sessions immediately preceding yesterday.
     *
     * The separate original entry filter also requires today's close to be
     * at least 1.5% below the highest close of the three sessions before today.
     */
    fun evaluateSignal(history: List<Bar>): Signal? {
        if (history.size < 60) return null
        val rows = history.sortedBy { it.date }
        val last = rows.last()
        val yesterday = rows[rows.lastIndex - 1]
        val dayBeforeYesterday = rows[rows.lastIndex - 2]

        if (rows.takeLast(60).any { it.nav == null || it.nav <= 0.0 || it.close <= 0.0 }) return null
        val paired = rows.takeLast(60)
        val premiums = paired.map { (it.close / it.nav!! - 1.0) * 100.0 }
        val currentPremium = premiums.last()
        val bubblePercentile = premiums.count { it <= currentPremium }.toDouble() / premiums.size * 100.0

        // 15 completed trading-session intervals: latest NAV vs. NAV 15 sessions earlier.
        if (rows.size < 16) return null
        val nav15Base = rows[rows.lastIndex - 15].nav ?: return null
        val nav15Now = last.nav ?: return null
        if (nav15Base <= 0.0) return null
        val navReturn15 = (nav15Now / nav15Base - 1.0) * 100.0

        // Yesterday's correction is measured against the three sessions before yesterday.
        if (rows.size < 6) return null
        val threeBeforeYesterday = rows.subList(rows.lastIndex - 5, rows.lastIndex - 2)
        val correctionReferenceHigh = threeBeforeYesterday.maxOf { it.close }
        val yesterdayCorrection = yesterday.close <= correctionReferenceHigh * (1.0 - PULLBACK_PERCENT / 100.0)

        // Today's separate distance-from-recent-high filter uses the three sessions before today.
        val priorThree = rows.subList(rows.lastIndex - 3, rows.lastIndex)
        val recentThreeHigh = priorThree.maxOf { it.close }
        val todayBelowHigh = last.close <= recentThreeHigh * (1.0 - PULLBACK_PERCENT / 100.0)

        val firstGreenAfterCorrection =
            last.close > yesterday.close &&
            yesterday.close < dayBeforeYesterday.close &&
            yesterdayCorrection

        if (bubblePercentile > BUBBLE_PERCENTILE_MAX) return null
        if (navReturn15 < NAV_RETURN_15D_MIN) return null
        if (!todayBelowHigh || !firstGreenAfterCorrection) return null

        return Signal(
            date = last.date,
            close = last.close,
            bubblePercentile60 = bubblePercentile,
            navReturn15 = navReturn15,
            recentThreeSessionHigh = recentThreeHigh,
            reasons = listOf(
                "درصدک حباب ۶۰روزه حداکثر ۲۵",
                "بازده NAV پانزده‌روزه غیرمنفی",
                "امروز مثبت و دیروز منفی",
                "افت دیروز حداقل ۱٫۵٪ از سقف سه جلسه پیش از دیروز",
                "پایانی امروز حداقل ۱٫۵٪ پایین‌تر از سقف سه جلسه قبل"
            )
        )
    }

    /** Mean of the latest 20 available daily traded values; null unless all 20 exist. */
    fun averageTradedValue20(history: List<Bar>): Double? {
        val values = history.sortedBy { it.date }.takeLast(20).mapNotNull { it.tradeValue }
        if (values.size != 20 || values.any { !it.isFinite() || it < 0.0 }) return null
        return values.average()
    }

    /** Select up to ten funds by 20-session average traded value, highest first. */
    fun topTenByLiquidity(histories: Map<String, List<Bar>>): List<String> =
        histories.mapNotNull { (symbol, bars) ->
            averageTradedValue20(bars)?.let { symbol to it }
        }.sortedByDescending { it.second }.take(10).map { it.first }
}
