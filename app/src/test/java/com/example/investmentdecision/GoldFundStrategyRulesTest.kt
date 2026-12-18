package com.example.investmentdecision

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Test

class GoldFundStrategyRulesTest {
    private fun validHistory(): List<GoldFundStrategyRules.Bar> {
        val rows = (0 until 60).map { i ->
            GoldFundStrategyRules.Bar(
                date = "202610" + (i + 1).toString().padStart(2, '0'),
                close = 100.0,
                nav = 100.0,
                tradeValue = 1_000_000.0
            )
        }.toMutableList()
        // The day before the signal is red and 3% below the preceding three-session peak.
        rows[58] = rows[58].copy(close = 97.0)
        // The signal day is green, while still at least 1.5% below the prior three-session high.
        rows[59] = rows[59].copy(close = 98.0)
        return rows
    }

    @Test
    fun firstGreenAfterOneRedCorrectionDayTriggers() {
        val signal = GoldFundStrategyRules.evaluateSignal(validHistory())
        assertNotNull(signal)
        assertEquals(98.0, signal!!.close, 0.0)
        assertEquals(0.0, signal.navReturn15, 0.0)
    }

    @Test
    fun twoRedDaysAreNotRequired() {
        val rows = validHistory().toMutableList()
        rows[57] = rows[57].copy(close = 100.0)
        val signal = GoldFundStrategyRules.evaluateSignal(rows)
        assertNotNull(signal)
    }

    @Test
    fun greenDayWithoutYesterdayCorrectionDoesNotTrigger() {
        val rows = validHistory().toMutableList()
        rows[58] = rows[58].copy(close = 99.0)
        rows[59] = rows[59].copy(close = 99.5)
        assertNull(GoldFundStrategyRules.evaluateSignal(rows))
    }

    @Test
    fun missingSixtyDayNavHistoryDoesNotCreateSignal() {
        val rows = validHistory().toMutableList()
        rows[10] = rows[10].copy(nav = null)
        assertNull(GoldFundStrategyRules.evaluateSignal(rows))
    }
}
