package com.example.investmentdecision

import android.content.ContentValues
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper

/**
 * Local store for paired daily closing-price and NAV observations.
 * A row is eligible for premium statistics and trading-day returns only
 * when both values are valid. NAV-only dates are retained for reference
 * but are not counted as exchange trading days.
 */
class GoldFundHistoryStore(context: Context) :
    SQLiteOpenHelper(context, "gold_fund_history.db", null, 2) {

    override fun onCreate(db: SQLiteDatabase) {
        db.execSQL(
            """
            CREATE TABLE daily_history (
                ins_code TEXT NOT NULL,
                trade_date TEXT NOT NULL,
                close_toman REAL,
                nav_toman REAL,
                high_toman REAL,
                low_toman REAL,
                trade_value_toman REAL,
                fetched_at INTEGER NOT NULL,
                PRIMARY KEY (ins_code, trade_date)
            )
            """.trimIndent()
        )
        db.execSQL("CREATE INDEX idx_history_date ON daily_history(ins_code, trade_date DESC)")
    }

    override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
        if (oldVersion < 2) {
            db.execSQL("ALTER TABLE daily_history ADD COLUMN high_toman REAL")
            db.execSQL("ALTER TABLE daily_history ADD COLUMN low_toman REAL")
            db.execSQL("ALTER TABLE daily_history ADD COLUMN trade_value_toman REAL")
        }
    }

    fun upsert(
        insCode: String,
        date: String,
        closeToman: Double?,
        navToman: Double?,
        highToman: Double? = null,
        lowToman: Double? = null,
        tradeValueToman: Double? = null
    ) {
        if (insCode.isBlank() || !date.matches(Regex("\\d{8}"))) return
        val db = writableDatabase
        var existingClose: Double? = null
        var existingNav: Double? = null
        var existingHigh: Double? = null
        var existingLow: Double? = null
        var existingTradeValue: Double? = null
        db.rawQuery(
            "SELECT close_toman, nav_toman, high_toman, low_toman, trade_value_toman FROM daily_history WHERE ins_code = ? AND trade_date = ?",
            arrayOf(insCode, date)
        ).use { cursor ->
            if (cursor.moveToFirst()) {
                if (!cursor.isNull(0)) existingClose = cursor.getDouble(0)
                if (!cursor.isNull(1)) existingNav = cursor.getDouble(1)
                if (!cursor.isNull(2)) existingHigh = cursor.getDouble(2)
                if (!cursor.isNull(3)) existingLow = cursor.getDouble(3)
                if (!cursor.isNull(4)) existingTradeValue = cursor.getDouble(4)
            }
        }
        // A missing value from one source must never erase a valid value already
        // collected from another source for the same fund/date.
        val finalClose = closeToman?.takeIf { it.isFinite() && it > 0.0 } ?: existingClose
        val finalNav = navToman?.takeIf { it.isFinite() && it > 0.0 } ?: existingNav
        val finalHigh = highToman?.takeIf { it.isFinite() && it > 0.0 } ?: existingHigh
        val finalLow = lowToman?.takeIf { it.isFinite() && it > 0.0 } ?: existingLow
        val finalTradeValue = tradeValueToman?.takeIf { it.isFinite() && it >= 0.0 } ?: existingTradeValue
        val values = ContentValues().apply {
            put("ins_code", insCode)
            put("trade_date", date)
            if (finalClose != null) put("close_toman", finalClose) else putNull("close_toman")
            if (finalNav != null) put("nav_toman", finalNav) else putNull("nav_toman")
            if (finalHigh != null) put("high_toman", finalHigh) else putNull("high_toman")
            if (finalLow != null) put("low_toman", finalLow) else putNull("low_toman")
            if (finalTradeValue != null) put("trade_value_toman", finalTradeValue) else putNull("trade_value_toman")
            put("fetched_at", System.currentTimeMillis())
        }
        db.insertWithOnConflict(
            "daily_history", null, values, SQLiteDatabase.CONFLICT_REPLACE
        )
    }

    data class PremiumPoint(val date: String, val premiumPercent: Double)

    fun latestPremiums(insCode: String, limit: Int = 60): List<PremiumPoint> {
        val result = mutableListOf<PremiumPoint>()
        readableDatabase.rawQuery(
            """
            SELECT trade_date, close_toman, nav_toman
            FROM daily_history
            WHERE ins_code = ? AND close_toman > 0 AND nav_toman > 0
            ORDER BY trade_date DESC LIMIT ?
            """.trimIndent(),
            arrayOf(insCode, limit.toString())
        ).use { cursor ->
            while (cursor.moveToNext()) {
                val close = cursor.getDouble(1)
                val nav = cursor.getDouble(2)
                if (nav > 0.0) {
                    result.add(PremiumPoint(cursor.getString(0), (close / nav - 1.0) * 100.0))
                }
            }
        }
        return result
    }

    /** Latest paired daily closes, newest first; used only for technical price levels. */
    fun latestClosingPrices(insCode: String, limit: Int = 60): List<Double> {
        val result = mutableListOf<Double>()
        readableDatabase.rawQuery(
            """
            SELECT close_toman FROM daily_history
            WHERE ins_code = ? AND close_toman > 0
            ORDER BY trade_date DESC LIMIT ?
            """.trimIndent(),
            arrayOf(insCode, limit.coerceIn(1, 120).toString())
        ).use { cursor ->
            while (cursor.moveToNext()) result.add(cursor.getDouble(0))
        }
        return result
    }

    fun pairedObservationCount(insCode: String): Int {
        readableDatabase.rawQuery(
            "SELECT COUNT(*) FROM daily_history WHERE ins_code = ? AND close_toman > 0 AND nav_toman > 0",
            arrayOf(insCode)
        ).use { cursor ->
            return if (cursor.moveToFirst()) cursor.getInt(0) else 0
        }
    }

    fun navReturnPercent(insCode: String, tradingDays: Int): Double? {
        if (tradingDays <= 0) return null
        val values = mutableListOf<Double>()
        readableDatabase.rawQuery(
            """
            SELECT nav_toman FROM daily_history
            WHERE ins_code = ? AND close_toman > 0 AND nav_toman > 0
            ORDER BY trade_date DESC LIMIT ?
            """.trimIndent(),
            arrayOf(insCode, (tradingDays + 1).toString())
        ).use { cursor ->
            while (cursor.moveToNext()) values.add(cursor.getDouble(0))
        }
        // These are explicitly trading-day returns: count only dates with a
        // valid exchange closing price AND a valid NAV. NAV-only publication
        // dates are retained in storage but must not shorten the trading window.
        if (values.size <= tradingDays) return null
        val latest = values.first()
        val prior = values[tradingDays]
        if (prior <= 0.0) return null
        return (latest / prior - 1.0) * 100.0
    }

    /** Latest valid closing-price date stored for this fund (Gregorian YYYYMMDD). */
    fun latestClosingDate(insCode: String): String? {
        readableDatabase.rawQuery(
            "SELECT MAX(trade_date) FROM daily_history WHERE ins_code = ? AND close_toman > 0",
            arrayOf(insCode)
        ).use { cursor ->
            return if (cursor.moveToFirst() && !cursor.isNull(0)) cursor.getString(0) else null
        }
    }

    /** Daily closes strictly after the signal date, oldest first, for forward evaluation. */
    fun closingObservationsAfter(
        insCode: String,
        signalDate: String,
        limit: Int = 10
    ): List<FundCloseObservation> {
        val result = mutableListOf<FundCloseObservation>()
        if (insCode.isBlank() || !signalDate.matches(Regex("\\d{8}"))) return result
        readableDatabase.rawQuery(
            """
            SELECT trade_date, close_toman FROM daily_history
            WHERE ins_code = ? AND trade_date > ? AND close_toman > 0
            ORDER BY trade_date ASC LIMIT ?
            """.trimIndent(),
            arrayOf(insCode, signalDate, limit.coerceIn(1, 60).toString())
        ).use { cursor ->
            while (cursor.moveToNext()) {
                result.add(FundCloseObservation(cursor.getString(0), cursor.getDouble(1)))
            }
        }
        return result
    }


    data class BacktestObservation(
        val date: String,
        val close: Double,
        val nav: Double?,
        val high: Double?,
        val low: Double?,
        val tradeValue: Double?
    )

    /** Historical market fields required for a reproducible strategy backtest. */
    fun backtestObservations(insCode: String, limit: Int = 180): List<BacktestObservation> {
        val result = mutableListOf<BacktestObservation>()
        readableDatabase.rawQuery(
            """
            SELECT trade_date, close_toman, nav_toman, high_toman, low_toman, trade_value_toman
            FROM daily_history
            WHERE ins_code = ? AND close_toman > 0
            ORDER BY trade_date ASC LIMIT ?
            """.trimIndent(),
            arrayOf(insCode, limit.coerceIn(1, 1000).toString())
        ).use { cursor ->
            while (cursor.moveToNext()) {
                result.add(
                    BacktestObservation(
                        date = cursor.getString(0),
                        close = cursor.getDouble(1),
                        nav = if (cursor.isNull(2)) null else cursor.getDouble(2),
                        high = if (cursor.isNull(3)) null else cursor.getDouble(3),
                        low = if (cursor.isNull(4)) null else cursor.getDouble(4),
                        tradeValue = if (cursor.isNull(5)) null else cursor.getDouble(5)
                    )
                )
            }
        }
        return result
    }

    fun backtestFieldCoverage(insCode: String): IntArray {
        readableDatabase.rawQuery(
            """
            SELECT COUNT(*),
                   SUM(CASE WHEN nav_toman > 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN high_toman > 0 AND low_toman > 0 THEN 1 ELSE 0 END),
                   SUM(CASE WHEN trade_value_toman >= 0 THEN 1 ELSE 0 END)
            FROM daily_history WHERE ins_code = ? AND close_toman > 0
            """.trimIndent(),
            arrayOf(insCode)
        ).use { cursor ->
            if (cursor.moveToFirst()) return IntArray(4) { i ->
                if (cursor.isNull(i)) 0 else cursor.getInt(i)
            }
        }
        return IntArray(4)
    }

    fun percentile60(insCode: String): Double? {
        val points = latestPremiums(insCode, 60)
        if (points.size < 60) return null
        val current = points.first().premiumPercent
        val belowOrEqual = points.count { it.premiumPercent <= current }
        return (belowOrEqual.toDouble() / points.size.toDouble()) * 100.0
    }
}
