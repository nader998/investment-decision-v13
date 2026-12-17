package com.example.investmentdecision

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class FundSignalEvaluatorTest {
    private fun signal() = FundSignalSnapshot(
        id = "test", fundName = "آزمایشی", insCode = "123", signalDate = "20261201",
        signalPrice = 105.0, entry1 = 100.0, entry2 = 90.0,
        stopLoss = 80.0, target1 = 115.0, target2 = 125.0
    )

    @Test
    fun noEntryIsReportedAsInactiveAndZeroReturn() {
        val result = FundSignalEvaluator.evaluate(
            signal(),
            listOf(FundCloseObservation("20261202", 105.0))
        ).first()
        assertNull(result.entry1Date)
        assertNull(result.entry2Date)
        assertEquals(0.0, result.profitUnits!!, 0.000001)
        assertEquals(0.0, result.returnPercent!!, 0.000001)
    }

    @Test
    fun stopBeforeAnyEntryExpiresTheSetupWithoutInventingATrade() {
        val result = FundSignalEvaluator.evaluate(
            signal(),
            listOf(FundCloseObservation("20261202", 79.0))
        ).first()
        assertNull(result.entry1Date)
        assertEquals("20261202", result.expiredDate)
        assertEquals(0.0, result.profitUnits!!, 0.000001)
    }

    @Test
    fun twoEntriesAndTwoTargetsSellHalfThenTheRemainder() {
        val rows = listOf(
            FundCloseObservation("20261202", 95.0),
            FundCloseObservation("20261203", 85.0),
            FundCloseObservation("20261204", 116.0),
            FundCloseObservation("20261205", 126.0)
        )
        val result = FundSignalEvaluator.evaluate(signal(), rows).last()
        assertEquals("20261202", result.entry1Date)
        assertEquals("20261203", result.entry2Date)
        assertEquals("20261204", result.target1Date)
        assertEquals("20261205", result.target2Date)
        assertNull(result.stopDate)
        assertEquals(26.6666667, result.returnPercent!!, 0.0001)
    }

    @Test
    fun secondEntryDoesNotActivateAfterFirstTargetWasSold() {
        val rows = listOf(
            FundCloseObservation("20261202", 95.0),
            FundCloseObservation("20261203", 116.0),
            FundCloseObservation("20261204", 85.0),
            FundCloseObservation("20261205", 126.0)
        )
        val result = FundSignalEvaluator.evaluate(signal(), rows).last()
        assertEquals("20261202", result.entry1Date)
        assertNull(result.entry2Date)
        assertEquals("20261203", result.target1Date)
        assertEquals("20261205", result.target2Date)
    }

    @Test
    fun emergencyExitClosesRemainingUnitsAtThatDaysClosingPrice() {
        val emergencySignal = signal().copy(emergencyExitDate = "20261203")
        val rows = listOf(
            FundCloseObservation("20261202", 95.0),
            FundCloseObservation("20261203", 110.0),
            FundCloseObservation("20261204", 126.0)
        )
        val result = FundSignalEvaluator.evaluate(emergencySignal, rows).last()
        assertEquals("20261202", result.entry1Date)
        assertEquals("20261203", result.emergencyExitDate)
        assertNull(result.target1Date)
        assertNull(result.target2Date)
        assertEquals(5.0, result.returnPercent!!, 0.0001)
        assertEquals(
            "خروج اضطراری / تغییر روند فعال شد؛ باقی‌مانده در قیمت پایانی فروخته شد",
            result.status
        )
    }

    @Test
    fun emergencyExitBeforeEntryPreventsOpeningANewPosition() {
        val emergencySignal = signal().copy(emergencyExitDate = "20261202")
        val rows = listOf(
            FundCloseObservation("20261202", 95.0),
            FundCloseObservation("20261203", 90.0)
        )
        val result = FundSignalEvaluator.evaluate(emergencySignal, rows).last()
        assertNull(result.entry1Date)
        assertEquals("20261202", result.emergencyExitDate)
        assertEquals(0.0, result.returnPercent!!, 0.0001)
    }

    @Test
    fun stopClosesAnOpenPosition() {
        val rows = listOf(
            FundCloseObservation("20261202", 95.0),
            FundCloseObservation("20261203", 79.0)
        )
        val result = FundSignalEvaluator.evaluate(signal(), rows).last()
        assertEquals("20261202", result.entry1Date)
        assertEquals("20261203", result.stopDate)
        assertNull(result.target1Date)
        assertEquals(-1.0, result.profitUnits!!, 0.0001)
    }
}
