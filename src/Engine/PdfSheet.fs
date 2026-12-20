namespace MC3.Engine

open System
open QuestPDF.Fluent
open QuestPDF.Helpers
open QuestPDF.Infrastructure

/// <summary>
/// Render the character sheet as PDF using QuestPDF.
///
/// Port of pdf_sheet.py (which used xhtml2pdf + jinja2). The layout is an
/// original design inspired by the official sheet: A4 landscape, two pages.
/// Page 1: attributes, derived statistics, skills grouped by attribute.
/// Page 2: background, talents, traits, belongings, life path events.
/// </summary>
module PdfSheet =

    let private brandRedHex = "#8C2F1A"
    let private headerBg = "#EFE6DA"
    let private attrBg = "#F7F1EA"
    let private textGrayHex = "#666666"
    let private emptyGrayHex = "#999999"
    let private borderGrayHex = "#999999"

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

    /// Render the character sheet PDF. Returns the PDF as a byte array.
    let renderPdf (c: Character) : byte array =
        QuestPDF.Settings.License <- LicenseType.Community
        let attributes, talents, derived = sheetContext c

        // Pre-compute wound values to avoid FS3373
        let head = Map.tryFind "head" derived.wounds |> Option.defaultValue 0
        let torso = Map.tryFind "torso" derived.wounds |> Option.defaultValue 0
        let arms = Map.tryFind "arms" derived.wounds |> Option.defaultValue 0
        let legs = Map.tryFind "legs" derived.wounds |> Option.defaultValue 0
        let serious = Map.tryFind "serious" derived.wounds |> Option.defaultValue 0
        let critical = Map.tryFind "critical" derived.wounds |> Option.defaultValue 0
        let woundsHeadTorso = $"{head} / {torso}"
        let woundsArmsLegs = $"{arms} / {legs}"
        let woundsSeriousCritical = $"{serious} / {critical}"
        let influenceStr = $"+{derived.influence}"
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

        let doc = Document.Create(fun doc ->
            // ===== PAGE 1 =====
            doc.Page(fun page ->
                page.Size(PageSizes.A4.Landscape()) |> ignore
                page.Margin(0.7f, Unit.Centimetre) |> ignore
                page.DefaultTextStyle(fun x -> x.FontSize(8.0f)) |> ignore

                page.Content().Column(fun col ->
                    col.Spacing(6.0f) |> ignore

                    // Header row
                    col.Item().Text(fun txt ->
                        txt.Span("Name: ").FontSize(7.0f).FontColor(textGrayHex) |> ignore
                        txt.Span(nameStr).FontSize(10.0f).Bold() |> ignore
                        txt.Span("    Faction: ").FontSize(7.0f).FontColor(textGrayHex) |> ignore
                        txt.Span(factionStr).FontSize(10.0f).Bold() |> ignore
                        txt.Span("    Age: ").FontSize(7.0f).FontColor(textGrayHex) |> ignore
                        txt.Span(ageStr).FontSize(10.0f).Bold() |> ignore
                        txt.Span("    Chronicle Pts: ").FontSize(7.0f).FontColor(textGrayHex) |> ignore
                        txt.Span(cpStr).FontSize(10.0f).Bold() |> ignore
                        txt.Span("    Earnings: ").FontSize(7.0f).FontColor(textGrayHex) |> ignore
                        txt.Span(earningsStr).FontSize(10.0f).Bold() |> ignore
                    ) |> ignore

                    // Attributes table
                    col.Item().Text("Attributes").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    col.Item().Table(fun table ->
                        table.ColumnsDefinition(fun cols ->
                            for a in attributes do
                                cols.RelativeColumn(1.0f) |> ignore
                        ) |> ignore
                        table.Cell().ColumnSpan(uint32 attributes.Length)
                            .Background(headerBg).Text("") |> ignore
                        // Attribute names row
                        for a in attributes do
                            table.Cell().BorderBottom(0.5f).BorderColor(borderGrayHex)
                                .Padding(2.0f).AlignCenter()
                                .Text(a.name).Bold().FontSize(7.0f) |> ignore
                        // Attribute values row
                        for a in attributes do
                            table.Cell().BorderBottom(0.5f).BorderColor(borderGrayHex)
                                .Background(attrBg).Padding(2.0f).AlignCenter()
                                .Text(string a.value).FontSize(13.0f).Bold() |> ignore
                    ) |> ignore

                    // Derived statistics
                    col.Item().Text("Derived Statistics").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    col.Item().Text(fun txt ->
                        txt.Span($"Ranged DB: {derived.rangedBonus}    ").Bold() |> ignore
                        txt.Span($"Close Combat DB: {derived.closeCombatBonus}    ").Bold() |> ignore
                        txt.Span($"Influence: {influenceStr}    ").Bold() |> ignore
                        txt.Span($"Mental Wounds: {derived.mentalWounds}    ").Bold() |> ignore
                        txt.Span($"Wounds H/T: {woundsHeadTorso}    ").Bold() |> ignore
                        txt.Span($"A/L: {woundsArmsLegs}    ").Bold() |> ignore
                        txt.Span($"S/C: {woundsSeriousCritical}").Bold() |> ignore
                    ) |> ignore

                    // Skills table
                    col.Item().Text("Skills").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    col.Item().Table(fun table ->
                        table.ColumnsDefinition(fun cols ->
                            cols.RelativeColumn(5.0f) |> ignore
                            cols.RelativeColumn(40.0f) |> ignore
                            cols.RelativeColumn(10.0f) |> ignore
                            cols.RelativeColumn(10.0f) |> ignore
                            cols.RelativeColumn(15.0f) |> ignore
                        ) |> ignore
                        table.Header(fun header ->
                            header.Cell().Background(headerBg).Text("Sig").Bold() |> ignore
                            header.Cell().Background(headerBg).Text("Skill").Bold() |> ignore
                            header.Cell().Background(headerBg).Text("Exp").Bold() |> ignore
                            header.Cell().Background(headerBg).Text("Foc").Bold() |> ignore
                            header.Cell().Background(headerBg).Text("Attribute").Bold() |> ignore
                        ) |> ignore
                        for a in attributes do
                            let attrHeader = $"{a.name} ({a.value})"
                            table.Cell().ColumnSpan(5u).Background(headerBg)
                                .Text(attrHeader).Bold().FontSize(8.0f) |> ignore
                            for s in a.skills do
                                let sigStr = if s.signature then "X" else ""
                                let expStr = if s.trained then string s.expertise else ""
                                let focStr = if s.trained then string s.focus else ""
                                table.Cell().BorderBottom(0.5f).BorderColor(borderGrayHex)
                                    .AlignCenter().Text(sigStr).FontColor(brandRedHex).Bold() |> ignore
                                table.Cell().BorderBottom(0.5f).BorderColor(borderGrayHex)
                                    .Padding(1.0f).Text(s.name) |> ignore
                                table.Cell().BorderBottom(0.5f).BorderColor(borderGrayHex)
                                    .AlignCenter().Text(expStr) |> ignore
                                table.Cell().BorderBottom(0.5f).BorderColor(borderGrayHex)
                                    .AlignCenter().Text(focStr) |> ignore
                                table.Cell().BorderBottom(0.5f).BorderColor(borderGrayHex)
                                    .Padding(1.0f).Text(a.name) |> ignore
                    ) |> ignore
                ) |> ignore
            ) |> ignore

            // ===== PAGE 2 =====
            doc.Page(fun page ->
                page.Size(PageSizes.A4.Landscape()) |> ignore
                page.Margin(0.7f, Unit.Centimetre) |> ignore
                page.DefaultTextStyle(fun x -> x.FontSize(8.0f)) |> ignore

                page.Content().Column(fun col ->
                    col.Spacing(6.0f) |> ignore

                    // Info line
                    col.Item().Text(fun txt ->
                        txt.Span($"Heritage: {heritageStr}    ").FontSize(8.0f) |> ignore
                        txt.Span($"Status: {statusStr}    ").FontSize(8.0f) |> ignore
                        txt.Span($"Environment: {environmentStr}    ").FontSize(8.0f) |> ignore
                        txt.Span($"Education: {educationStr}    ").FontSize(8.0f) |> ignore
                        txt.Span($"Assets: {assetsStr}").FontSize(8.0f) |> ignore
                    ) |> ignore

                    col.Item().Text(fun txt ->
                        txt.Span($"Careers: {careersStr}    ").FontSize(8.0f) |> ignore
                        txt.Span($"Iconic: {iconicStr}    ").FontSize(8.0f) |> ignore
                        txt.Span($"Languages: {languagesStr}").FontSize(8.0f) |> ignore
                    ) |> ignore

                    // Talents
                    col.Item().Text("Talents").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    if List.isEmpty talents then
                        col.Item().Text("No talents.").Italic().FontColor(emptyGrayHex) |> ignore
                    else
                        for t in talents do
                            let talentLine =
                                if String.IsNullOrEmpty(t.skill) then t.name
                                else $"{t.name} ({t.skill})"
                            col.Item().Text($"• {talentLine}") |> ignore

                    // Traits
                    col.Item().Text("Traits").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    if List.isEmpty c.traits then
                        col.Item().Text("No traits.").Italic().FontColor(emptyGrayHex) |> ignore
                    else
                        for t in c.traits do
                            col.Item().Text($"• {t}") |> ignore

                    // Relationship
                    col.Item().Text("Relationship").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    col.Item().Text(relationshipStr) |> ignore

                    // Belongings
                    col.Item().Text("Belongings").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    if List.isEmpty c.equipment then
                        col.Item().Text("No belongings recorded.").Italic().FontColor(emptyGrayHex) |> ignore
                    else
                        for e in c.equipment do
                            col.Item().Text($"• {e}") |> ignore

                    // Life Path Events
                    col.Item().Text("Life Path Events").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                    if List.isEmpty c.background then
                        col.Item().Text("No events recorded.").Italic().FontColor(emptyGrayHex) |> ignore
                    else
                        for e in c.background do
                            col.Item().Text($"• {e}") |> ignore

                    // Notes
                    if not (List.isEmpty c.notes) then
                        col.Item().Text("Notes").Bold().FontSize(10.0f).FontColor(brandRedHex) |> ignore
                        for n in c.notes do
                            col.Item().Text($"• {n}") |> ignore
                ) |> ignore
            ) |> ignore
        )

        doc.GeneratePdf()
