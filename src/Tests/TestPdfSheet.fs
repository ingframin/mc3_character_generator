namespace MC3.Tests

open System
open Xunit
open MC3.Engine

/// Tests for the QuestPDF character sheet (port of test_pdf_sheet.py).
///
/// The Python original used xhtml2pdf + jinja2; the F# port uses QuestPDF.
/// These tests verify the sheet context contract and that renderPdf produces
/// a non-empty, valid PDF.
module TestPdfSheet =

    let private makeCharacter () : Character =
        let lp = Lifepath.create 5 false false
        lp.character

    [<Fact>]
    let ``sheetContext returns attributes with skills for every attribute`` () =
        let c = makeCharacter ()
        let attributes, _, _ = PdfSheet.sheetContext c
        Assert.NotEmpty(attributes)
        // Every attribute has a name, value, and skills list
        for a in attributes do
            Assert.False(String.IsNullOrEmpty(a.name))
            Assert.True(a.value >= 0)
            Assert.NotNull(a.skills)

    [<Fact>]
    let ``sheetContext maps talents to their parent skill`` () =
        let c = makeCharacter ()
        // Give the character a talent
        let c' = { c with talents = ["Citizen"] }
        let _, talents, _ = PdfSheet.sheetContext c'
        Assert.Contains(talents, fun t -> t.name = "Citizen")

    [<Fact>]
    let ``sheetContext computes derived statistics`` () =
        let c = makeCharacter ()
        let _, _, derived = PdfSheet.sheetContext c
        // Derived stats should have non-negative values
        Assert.True(derived.rangedBonus >= 0)
        Assert.True(derived.closeCombatBonus >= 0)
        Assert.True(derived.mentalWounds > 0)
        Assert.NotEmpty(derived.wounds)

    [<Fact>]
    let ``renderPdf produces a non-empty PDF byte array`` () =
        let c = makeCharacter ()
        let pdf = PdfSheet.renderPdf c
        Assert.NotEmpty(pdf)
        Assert.True(pdf.Length > 100, "PDF should be at least 100 bytes")

    [<Fact>]
    let ``renderPdf produces a valid PDF header`` () =
        let c = makeCharacter ()
        let pdf = PdfSheet.renderPdf c
        // PDF files start with %PDF-
        let header = System.Text.Encoding.ASCII.GetString(pdf, 0, 5)
        Assert.Equal("%PDF-", header)

    [<Fact>]
    let ``renderPdf works for a character with talents, traits, and equipment`` () =
        let c = makeCharacter ()
        let c' =
            { c with
                name = "Test Character"
                talents = ["Citizen"; "Warrior"]
                traits = ["Brave"; "Loyal"]
                equipment = ["Sword"; "Armor"]
                languages = ["High Gothic"; "Local Dialect"]
                careers = ["Soldier"; "Scout"]
                background = ["Born on a colony world"; "Joined the army"] }
        let pdf = PdfSheet.renderPdf c'
        Assert.NotEmpty(pdf)
        let header = System.Text.Encoding.ASCII.GetString(pdf, 0, 5)
        Assert.Equal("%PDF-", header)
