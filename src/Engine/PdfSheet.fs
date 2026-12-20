namespace MC3.Engine

open System
open System.IO
open PdfSharp.Pdf
open PdfSharp.Drawing

/// <summary>
/// Render the character sheet as PDF using PDFsharp.
///
/// Port of pdf_sheet.py (which used xhtml2pdf + jinja2). The layout is an
/// original design inspired by the official sheet: A4 landscape, two pages.
/// Page 1: attributes, derived statistics, skills grouped by attribute.
/// Page 2: background, talents, traits, belongings, life path events.
///
/// Uses PDFsharp instead of QuestPDF to avoid ~60MB of native Skia
/// libraries in the published output. PDFsharp is purely managed code.
/// </summary>
module PdfSheet =

    // A4 landscape in points (1/72 inch): 842 x 595
    let private pageWidth = 842.0
    let private pageHeight = 595.0
    let private margin = 20.0  // ~0.7cm
    let private contentWidth = pageWidth - 2.0 * margin

    // Colors (RGB)
    let private brandRed = XColor.FromArgb(0x8C, 0x2F, 0x1A)
    let private headerBg = XColor.FromArgb(0xEF, 0xE6, 0xDA)
    let private attrBg = XColor.FromArgb(0xF7, 0xF1, 0xEA)
    let private textGray = XColor.FromArgb(0x66, 0x66, 0x66)
    let private emptyGray = XColor.FromArgb(0x99, 0x99, 0x99)
    let private borderGray = XColor.FromArgb(0x99, 0x99, 0x99)

    // Fonts — use embedded Liberation Sans (metric-compatible with Arial)
    // for consistent cross-platform rendering.
    let private fontRegular size = new XFont(FontResolver.familyName, size, XFontStyleEx.Regular)
    let private fontBold size = new XFont(FontResolver.familyName, size, XFontStyleEx.Bold)
    let private fontItalic size = new XFont(FontResolver.familyName, size, XFontStyleEx.Italic)

    /// Build the sheet context: attributes with their skills, talents with
    /// their parent skill, and derived statistics.
    let sheetContext (c: Character) =
        let attributes =
            Tables.attributes()
            |> Seq.choose (fun item ->
                match item with
                | :? System.Text.Json.Nodes.JsonObject as a -> Some a
                | _ -> None)
            |> Seq.map (fun a ->
                let name = Tables.getString "name" a
                let value = Character.attr name c
                let skillNames = Tables.getStringList "skills" a
                let skills =
                    skillNames
                    |> List.map (fun skillName ->
                        let s = Character.skill skillName c
                        {| name = skillName
                           expertise = s.expertise
                           focus = s.focus
                           signature = s.signature
                           trained = s.expertise > 0 || s.focus > 0 || s.signature |})
                {| name = name; value = value; skills = skills |})
            |> Seq.toList

        let talentSkill =
            Tables.talents()
            |> Seq.choose (fun item ->
                match item with
                | :? System.Text.Json.Nodes.JsonObject as tree -> Some tree
                | _ -> None)
            |> Seq.collect (fun tree ->
                let skill = Tables.getString "skill" tree
                match tree.["talents"] with
                | :? System.Text.Json.Nodes.JsonArray as arr ->
                    arr
                    |> Seq.choose (fun t ->
                        match t with
                        | :? System.Text.Json.Nodes.JsonObject as tobj ->
                            Some (Tables.getString "name" tobj, skill)
                        | _ -> None)
                | _ -> Seq.empty)
            |> Map.ofSeq

        let talents =
            c.talents
            |> List.map (fun t ->
                let skill = Map.tryFind t talentSkill |> Option.defaultValue ""
                {| name = t; skill = skill |})

        let derived = DerivedStats.derive c
        attributes, talents, derived

    /// Draw a section header (bold, brand red, 10pt) and return advanced Y.
    let private drawSectionHeader (g: XGraphics) (y: float) (text: string) : float =
        g.DrawString(text, fontBold 10.0, new XSolidBrush(brandRed), new XPoint(margin, y))
        y + 14.0

    /// Draw a text line and return advanced Y.
    let private drawText (g: XGraphics) (y: float) (text: string) (font: XFont) (color: XColor) : float =
        g.DrawString(text, font, new XSolidBrush(color), new XPoint(margin, y))
        y + font.GetHeight() + 2.0

    /// Draw a bullet list item and return advanced Y.
    let private drawBullet (g: XGraphics) (y: float) (text: string) : float =
        g.DrawString($"• {text}", fontRegular 8.0, XBrushes.Black, new XPoint(margin + 4.0, y))
        y + 11.0

    /// Draw an empty-state italic message and return advanced Y.
    let private drawEmpty (g: XGraphics) (y: float) (text: string) : float =
        g.DrawString(text, fontItalic 8.0, new XSolidBrush(emptyGray), new XPoint(margin, y))
        y + 11.0

    /// Render the character sheet PDF. Returns the PDF as a byte array.
    let renderPdf (c: Character) : byte array =
        // Register the embedded font resolver before creating any fonts.
        FontResolver.register ()
        let attributes, talents, derived = sheetContext c

        // Pre-compute display strings
        let head = Map.tryFind "head" derived.wounds |> Option.defaultValue 0
        let torso = Map.tryFind "torso" derived.wounds |> Option.defaultValue 0
        let arms = Map.tryFind "arms" derived.wounds |> Option.defaultValue 0
        let legs = Map.tryFind "legs" derived.wounds |> Option.defaultValue 0
        let serious = Map.tryFind "serious" derived.wounds |> Option.defaultValue 0
        let critical = Map.tryFind "critical" derived.wounds |> Option.defaultValue 0
        let nameStr = if String.IsNullOrEmpty(c.name) then "Unnamed" else c.name
        let factionStr = c.faction |> Option.defaultValue "—"
        let ageStr = string c.age
        let cpStr = string c.chroniclePoints
        let earningsStr = string c.earningsRating
        let heritageStr = c.heritage |> Option.defaultValue "—"
        let statusStr = c.socialStatus |> Option.defaultValue "—"
        let environmentStr = c.environment |> Option.defaultValue "—"
        let educationStr = c.education |> Option.defaultValue "—"
        let assetsStr = string derived.assets
        let careersStr = if List.isEmpty c.careers then "—" else String.concat ", " c.careers
        let iconicStr = c.iconicCareer |> Option.defaultValue "—"
        let languagesStr = if List.isEmpty c.languages then "—" else String.concat ", " c.languages
        let relationshipStr = c.relationship |> Option.defaultValue "—"

        use doc = new PdfDocument()

        // ===== PAGE 1 =====
        let page1 = doc.AddPage()
        page1.Width <- XUnit.FromPoint(pageWidth)
        page1.Height <- XUnit.FromPoint(pageHeight)
        use g1 = XGraphics.FromPdfPage(page1)
        let mutable y = margin + 10.0

        // Header row: Name, Faction, Age, CP, Earnings
        let headerFont = fontBold 10.0
        let labelFont = fontRegular 7.0
        let mutable x = margin
        let drawHeaderPair (label: string) (value: string) =
            g1.DrawString(label, labelFont, new XSolidBrush(textGray), new XPoint(x, y))
            let labelWidth = g1.MeasureString(label, labelFont).Width
            x <- x + labelWidth + 2.0
            g1.DrawString(value, headerFont, XBrushes.Black, new XPoint(x, y))
            let valueWidth = g1.MeasureString(value, headerFont).Width
            x <- x + valueWidth + 12.0

        drawHeaderPair "Name: " nameStr
        drawHeaderPair "Faction: " factionStr
        drawHeaderPair "Age: " ageStr
        drawHeaderPair "CP: " cpStr
        drawHeaderPair "Earnings: " earningsStr
        y <- y + 18.0

        // Attributes table
        y <- drawSectionHeader g1 y "Attributes"
        let attrCount = List.length attributes
        let colWidth = contentWidth / float attrCount
        let borderPen = new XPen(borderGray, 0.5)
        // Attribute names row
        let mutable ax = margin
        for a in attributes do
            let rect = new XRect(ax, y, colWidth, 12.0)
            g1.DrawRectangle(borderPen, rect)
            let textWidth = g1.MeasureString(a.name, fontBold 7.0).Width
            g1.DrawString(a.name, fontBold 7.0, XBrushes.Black,
                new XPoint(ax + (colWidth - textWidth) / 2.0, y + 9.0))
            ax <- ax + colWidth
        y <- y + 12.0
        // Attribute values row
        ax <- margin
        for a in attributes do
            let rect = new XRect(ax, y, colWidth, 18.0)
            g1.DrawRectangle(new XSolidBrush(attrBg), rect)
            g1.DrawRectangle(borderPen, rect)
            let valStr = string a.value
            let textWidth = g1.MeasureString(valStr, fontBold 13.0).Width
            g1.DrawString(valStr, fontBold 13.0, XBrushes.Black,
                new XPoint(ax + (colWidth - textWidth) / 2.0, y + 14.0))
            ax <- ax + colWidth
        y <- y + 24.0

        // Derived statistics
        y <- drawSectionHeader g1 y "Derived Statistics"
        let derivedLine =
            $"Ranged DB: {derived.rangedBonus}    Close Combat DB: {derived.closeCombatBonus}    " +
            $"Influence: +{derived.influence}    Mental Wounds: {derived.mentalWounds}    " +
            $"Wounds H/T: {head}/{torso}    A/L: {arms}/{legs}    S/C: {serious}/{critical}"
        y <- drawText g1 y derivedLine (fontBold 8.0) XColors.Black
        y <- y + 4.0

        // Skills table
        y <- drawSectionHeader g1 y "Skills"
        // Column widths: Sig, Skill, Exp, Foc, Attribute
        let sigW = contentWidth * 0.05
        let skillW = contentWidth * 0.40
        let expW = contentWidth * 0.10
        let focW = contentWidth * 0.10
        let attrW = contentWidth * 0.35
        let rowH = 11.0

        // Header row
        let drawHeaderCell (cx: float) (cw: float) (text: string) =
            let rect = new XRect(cx, y, cw, rowH)
            g1.DrawRectangle(new XSolidBrush(headerBg), rect)
            g1.DrawString(text, fontBold 8.0, XBrushes.Black, new XPoint(cx + 2.0, y + 9.0))
        drawHeaderCell margin sigW "Sig"
        drawHeaderCell (margin + sigW) skillW "Skill"
        drawHeaderCell (margin + sigW + skillW) expW "Exp"
        drawHeaderCell (margin + sigW + skillW + expW) focW "Foc"
        drawHeaderCell (margin + sigW + skillW + expW + focW) attrW "Attribute"
        y <- y + rowH

        // Skill rows grouped by attribute
        for a in attributes do
            // Attribute group header
            let rect = new XRect(margin, y, contentWidth, rowH)
            g1.DrawRectangle(new XSolidBrush(headerBg), rect)
            g1.DrawString($"{a.name} ({a.value})", fontBold 8.0, XBrushes.Black,
                new XPoint(margin + 2.0, y + 9.0))
            y <- y + rowH
            for s in a.skills do
                let expStr = if s.trained then string s.expertise else ""
                let focStr = if s.trained then string s.focus else ""
                // Sig
                g1.DrawRectangle(borderPen, new XRect(margin, y, sigW, rowH))
                if s.signature then
                    let tw = g1.MeasureString("X", fontBold 8.0).Width
                    g1.DrawString("X", fontBold 8.0, new XSolidBrush(brandRed),
                        new XPoint(margin + (sigW - tw) / 2.0, y + 9.0))
                // Skill name
                g1.DrawRectangle(borderPen, new XRect(margin + sigW, y, skillW, rowH))
                g1.DrawString(s.name, fontRegular 8.0, XBrushes.Black,
                    new XPoint(margin + sigW + 2.0, y + 9.0))
                // Exp
                g1.DrawRectangle(borderPen, new XRect(margin + sigW + skillW, y, expW, rowH))
                if s.trained then
                    let tw = g1.MeasureString(expStr, fontRegular 8.0).Width
                    g1.DrawString(expStr, fontRegular 8.0, XBrushes.Black,
                        new XPoint(margin + sigW + skillW + (expW - tw) / 2.0, y + 9.0))
                // Foc
                g1.DrawRectangle(borderPen, new XRect(margin + sigW + skillW + expW, y, focW, rowH))
                if s.trained then
                    let tw = g1.MeasureString(focStr, fontRegular 8.0).Width
                    g1.DrawString(focStr, fontRegular 8.0, XBrushes.Black,
                        new XPoint(margin + sigW + skillW + expW + (focW - tw) / 2.0, y + 9.0))
                // Attribute
                g1.DrawRectangle(borderPen, new XRect(margin + sigW + skillW + expW + focW, y, attrW, rowH))
                g1.DrawString(a.name, fontRegular 8.0, XBrushes.Black,
                    new XPoint(margin + sigW + skillW + expW + focW + 2.0, y + 9.0))
                y <- y + rowH

        // ===== PAGE 2 =====
        let page2 = doc.AddPage()
        page2.Width <- XUnit.FromPoint(pageWidth)
        page2.Height <- XUnit.FromPoint(pageHeight)
        use g2 = XGraphics.FromPdfPage(page2)
        y <- margin + 10.0

        // Info lines
        y <- drawText g2 y $"Heritage: {heritageStr}    Status: {statusStr}    Environment: {environmentStr}    Education: {educationStr}    Assets: {assetsStr}" (fontRegular 8.0) XColors.Black
        y <- drawText g2 y $"Careers: {careersStr}    Iconic: {iconicStr}    Languages: {languagesStr}" (fontRegular 8.0) XColors.Black
        y <- y + 6.0

        // Talents
        y <- drawSectionHeader g2 y "Talents"
        if List.isEmpty talents then
            y <- drawEmpty g2 y "No talents."
        else
            for t in talents do
                let line = if String.IsNullOrEmpty(t.skill) then t.name else $"{t.name} ({t.skill})"
                y <- drawBullet g2 y line
        y <- y + 4.0

        // Traits
        y <- drawSectionHeader g2 y "Traits"
        if List.isEmpty c.traits then
            y <- drawEmpty g2 y "No traits."
        else
            for t in c.traits do
                y <- drawBullet g2 y t
        y <- y + 4.0

        // Relationship
        y <- drawSectionHeader g2 y "Relationship"
        y <- drawText g2 y relationshipStr (fontRegular 8.0) XColors.Black
        y <- y + 4.0

        // Belongings
        y <- drawSectionHeader g2 y "Belongings"
        if List.isEmpty c.equipment then
            y <- drawEmpty g2 y "No belongings recorded."
        else
            for e in c.equipment do
                y <- drawBullet g2 y e
        y <- y + 4.0

        // Life Path Events
        y <- drawSectionHeader g2 y "Life Path Events"
        if List.isEmpty c.background then
            y <- drawEmpty g2 y "No events recorded."
        else
            for e in c.background do
                y <- drawBullet g2 y e
        y <- y + 4.0

        // Notes
        if not (List.isEmpty c.notes) then
            y <- drawSectionHeader g2 y "Notes"
            for n in c.notes do
                y <- drawBullet g2 y n

        // Save to memory stream
        use ms = new MemoryStream()
        doc.Save(ms, false)
        ms.ToArray()