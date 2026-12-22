namespace MC3.Web

open System.Text.Json.Nodes
open Giraffe.ViewEngine
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// HTML views for the web UI, built with Giraffe.ViewEngine. Port of the
/// Jinja2 templates in reference/src/templates.
///
/// The routes only translate HTTP to and from the lifepath controller and build
/// the page context; the rules themselves are in the engine. These views render
/// that context — they know no individual step beyond Decision 1 (attributes)
/// and the entry-test display.
/// </summary>
module Views =

    // ------------------------------------------------------------------
    // Page context types (built by the routes, rendered here)
    // ------------------------------------------------------------------

    /// Everything the decision page renders.
    type DecisionPageContext = {
        title: string
        prompt: string
        lpAvailable: int
        pendingLp: int
        character: Character
        resultLines: (string * string) list
        hasResult: bool
        options: OptionItem list
        optionsHeading: string
        picking: bool
        free: bool
        canRoll: bool
        rollCost: int
        rerolls: RerollItem list
        extras: ExtraActionItem list
        choices: ChoiceSpec list
        testInfo: JsonObject option
        error: string
        notice: string option
        formAction: string
        isDone: bool
        saved: FormData
        formRulesJson: string
    }

    /// Everything the Decision 1 (starting attributes) page renders.
    type AttributesPageContext = {
        title: string
        prompt: string
        attributes: (string * int) list
        totalPoints: int
        initialLp: int
        free: bool
        saved: FormData
        error: string
        lpAvailable: int
        pendingLp: int
        character: Character
        nextOk: bool
    }

    // ------------------------------------------------------------------
    // Shared chrome
    // ------------------------------------------------------------------

    /// The shared page head: charset, viewport, stylesheet and htmx.
    let private pageHead (pageTitle: string) =
        head [] [
            meta [ attr "charset" "utf-8" ]
            meta [ attr "name" "viewport"; attr "content" "width=device-width, initial-scale=1" ]
            title [] [ str $"{pageTitle} - Mutant Chronicles" ]
            link [ _rel "stylesheet"; _href "/assets/style.css" ]
            script [ _src "/assets/htmx.min.js"; attr "defer" "defer" ] []
        ]

    /// The status bar shown on the lifepath pages: Life points, age, faction
    /// and the navigation links.
    let private statusBar (lpAvailable: int) (pendingLp: int) (age: int)
            (faction: string option) =
        p [ _class "statusbar" ] [
            str "Life points available: "
            b [] [ str (string lpAvailable) ]
            if pendingLp > 0 then str $" ({pendingLp} committed)"
            str $" | Age: {age}"
            match faction with
            | Some f when f <> "" -> str $" | Faction: {f}"
            | _ -> ()
            str " | "
            a [ _href "/character" ] [ str "Character sheet" ]
            str " | "
            a [ _href "/undo" ] [ str "Undo last step" ]
            str " | "
            a [ _href "/archive/" ] [ str "Archive" ]
        ]

    /// A hidden input carrying the posted action name.
    let private actionInput (action: string) =
        input [ _type "hidden"; _name "action"; _value action ]

    /// An error/notice banner, when present.
    let private banner (className: string) (message: string) =
        if System.String.IsNullOrEmpty message then []
        else [ div [ _class className ] [ str message ] ]

    /// The sidebar shown on lifepath pages: Life points, character summary,
    /// attributes, skills and talents. Port of templates/sidebar.html.
    /// The CSS grid (main.layout) expects this as the first column — without
    /// it the content div lands in the 280px sidebar column.
    let private sidebar (c: Character) (lpAvailable: int) (pendingLp: int) =
        aside [ _class "sidebar" ] [
            div [ _class "lp-box" ] [
                span [ _class "lp-label" ] [ str "Life points" ]
                span [ _class "lp-value" ] [ str (string lpAvailable) ]
                if pendingLp > 0 then
                    small [] [ str $"{pendingLp} committed in this step" ]
            ]
            h2 [] [ str "Character" ]
            let statusText = c.socialStatus |> Option.defaultValue "-"
            let factionText = c.faction |> Option.defaultValue "-"
            p [] [
                str factionText
                match c.heritage with
                | Some h when Some h <> c.faction -> str $" ({h})"
                | _ -> ()
                br []
                str $"Status: {statusText}"
                br []
                str $"Age: {c.age}"
            ]
            h2 [] [ str "Attributes" ]
            table [ _class "side" ] [
                for (name, value) in c.attributes |> Map.toList do
                    tr [] [ th [] [ str name ]; td [] [ str (string value) ] ]
            ]
            let trainedSkills =
                c.skills
                |> Map.toList
                |> List.filter (fun (_, s) -> s.expertise > 0 || s.focus > 0 || s.signature)
            if not (List.isEmpty trainedSkills) then
                h2 [] [ str "Skills (E/F)" ]
                table [ _class "side" ] [
                    for (name, s) in trainedSkills do
                        tr [] [
                            th [] [ str (if s.signature then $"{name} ★" else name) ]
                            td [] [ str $"{s.expertise} / {s.focus}" ]
                        ]
                ]
                small [] [ str "★ = Signature Skill" ]
            if not (List.isEmpty c.talents) then
                h2 [] [ str "Talents" ]
                ul [] [
                    for t in c.talents do
                        li [] [ str t ]
                ]
        ]

    // ------------------------------------------------------------------
    // Landing page
    // ------------------------------------------------------------------

    /// The landing page with the generation-method buttons.
    let homePage (desktopMode: bool) : XmlNode =
        html [] [
            pageHead "Character Generator"
            body [] [
                main [ _class "page" ] [
                    p [ attr "align" "center" ] [
                        img [ _class "logo"; _src "/assets/logo.png"; _alt "Mutant Chronicles" ]
                    ]
                    h1 [] [ str "Mutant Chronicles Character Generator" ]
                    div [ _id "button-menu" ] [
                        p [] [
                            label [] [
                                input [ _type "checkbox"; _id "event-per-year" ]
                                str " Career events: one full event per year spent in a career (the books also say one event per career; tick to use the per-year rule instead)"
                            ]
                        ]
                        button [ attr "onclick" "startMethod('/standard_generation')"; _type "button" ] [ str " Standard method" ]
                        button [ attr "onclick" "startMethod('/points_system')"; _type "button" ] [ str " 12 Life Points" ]
                        button [ attr "onclick" "startMethod('/free_character')"; _type "button" ] [ str " Free method " ]
                        button [ attr "onclick" "location.href='/archive/'"; _type "button" ] [ str " Character archive " ]
                        if desktopMode then
                            button [ attr "onclick" "location.href='/close'"; _type "button" ] [ str " Close application " ]
                    ]
                    script [] [
                        rawText "
                            // the career-event rule checkbox rides along on the method URLs
                            function startMethod(url) {
                                var box = document.getElementById('event-per-year');
                                if (box && box.checked) {
                                    url += (url.indexOf('?') === -1 ? '?' : '&') + 'event_per_year=1';
                                }
                                location.href = url;
                            }
                        "
                    ]
                    div [ _class "copyrightnote" ] [
                        p [] [
                            str "Author: Franco Minucci (franco.minucci AT ingframin.eu)"
                            br []
                            str "Character Generator tool for Mutant Chronicles 3rd edition RPG."
                            br []
                            str "This software is a fan made program provided as-is with GPLv3 license."
                        ]
                    ]
                ]
            ]
        ]

    // ------------------------------------------------------------------
    // Decision page
    // ------------------------------------------------------------------

    /// One choice spec as a form field (select / multi / number / text).
    let private renderChoice (saved: FormData) (spec: ChoiceSpec) : XmlNode =
        match spec.kind with
        | ChoiceKind.Note ->
            // Informational only: a plain message, no form field, nothing posted.
            div [ _class "choice" ] [
                p [ _class "notice" ] [ str spec.label ]
            ]
        | _ ->
            let field =
                match spec.kind with
                | ChoiceKind.Select ->
                    select ([ _name spec.name; attr "data-required" "1" ]) [
                        yield option [ _value "" ] []
                        for o in spec.options do
                            let isSaved =
                                FormData.tryGet spec.name saved |> Option.exists (fun v -> v = o)
                            yield option ([ _value o ] @ (if isSaved then [ attr "selected" "selected" ] else [])) [ str o ]
                    ]
                | ChoiceKind.Multi ->
                    let savedValues = FormData.getAll spec.name saved
                    div [] [
                        for o in spec.options do
                            let isChecked = List.contains o savedValues
                            yield label [ _class "inline" ] [
                                input ([ _type "checkbox"; _name spec.name; _value o ]
                                       @ (match spec.count with Some c -> [ attr "data-count" (string c) ] | None -> [])
                                       @ (if isChecked then [ attr "checked" "checked" ] else []))
                                str $" {o}"
                            ]
                        match spec.count with
                        | Some c -> yield small [] [ str $"Choose {c} exactly" ]
                        | None -> ()
                    ]
                | ChoiceKind.Number ->
                    let minV = spec.minValue |> Option.defaultValue 0
                    let maxV = spec.maxValue |> Option.defaultValue 99
                    let current = FormData.tryGet spec.name saved |> Option.defaultValue (string minV)
                    input [ _type "number"; _name spec.name; _min (string minV); _max (string maxV); _value current ]
                | ChoiceKind.Text ->
                    let current = FormData.tryGet spec.name saved |> Option.defaultValue ""
                    input [ _type "text"; _name spec.name; attr "size" "60"; _value current ]
                | ChoiceKind.Note ->
                    // Unreachable: the outer match handles Note above.
                    failwith "Note spec reached inner match"
            div [ _class "choice" ] [
                label [] [ b [] [ str spec.label ] ]
                br []
                field
            ]

    /// The entry-test result line, when the step carries a test.
    let private renderTestInfo (test: JsonObject) : XmlNode =
        let skill = Tables.getString "skill" test
        let tn = Tables.getInt "tn" test
        let difficulty = Tables.getInt "difficulty" test
        let successes = Tables.getInt "successes" test
        let passed =
            match test.["passed"] with
            | :? JsonValue as v ->
                match v.TryGetValue<bool>() with
                | true, b -> b
                | false, _ -> false
            | _ -> false
        p [] [
            str $"Entry test: {skill} — TN {tn} against D{difficulty}; {successes} successes — "
            if passed then b [] [ str "PASSED" ] else b [] [ str "FAILED" ]
        ]

    /// The main lifepath decision page.
    let decisionPage (ctx: DecisionPageContext) : XmlNode =
        let c = ctx.character
        html [] [
            pageHead ctx.title
            body [] [
                main [ _class "layout" ] [
                    sidebar c ctx.lpAvailable ctx.pendingLp
                    div [ _class "content" ] [
                        h1 [] [ str ctx.title ]
                        p [] [ str ctx.prompt ]
                        statusBar ctx.lpAvailable ctx.pendingLp c.age c.faction
                        yield! banner "error" ctx.error
                        match ctx.notice with
                        | Some n -> yield! banner "notice" n
                        | None -> ()
                        if ctx.hasResult then
                            h2 [] [ str "Result" ]
                            table [ _class "result" ] [
                                for (label, value) in ctx.resultLines do
                                    tr [] [ th [] [ str label ]; td [] [ str value ] ]
                            ]
                            match ctx.testInfo with
                            | Some t -> renderTestInfo t
                            | None -> ()
                        if not ctx.hasResult || ctx.picking then
                            if ctx.canRoll then
                                let rollDisabled = ctx.rollCost > ctx.lpAvailable
                                div [ _class "actions" ] [
                                    form [ _method "POST" ] [
                                        actionInput "roll"
                                        button ([ _type "submit" ]
                                                @ (if rollDisabled then [ attr "disabled" "disabled" ] else [])) [
                                            str "Roll"
                                            if ctx.rollCost > 0 then str $" ({ctx.rollCost} LP)"
                                            if rollDisabled then str " — not enough Life points"
                                        ]
                                    ]
                                ]
                            h2 [] [ str ctx.optionsHeading ]
                            form [ _method "POST"; _class "actions options-grid" ] [
                                actionInput "option"
                                for opt in ctx.options do
                                    let disabled = opt.lp > ctx.lpAvailable
                                    button ([ _type "submit"; _name "option_id"; _value opt.id ]
                                            @ (if disabled then [ attr "disabled" "disabled" ] else [])) [
                                        str opt.label
                                        if opt.lp > 0 then str $" ({opt.lp} LP)"
                                        match opt.note with
                                        | Some n when n <> "" -> str $" [{n}]"
                                        | _ -> ()
                                        if disabled then str " — not enough Life points"
                                    ]
                            ]
                        if ctx.hasResult then
                            if not (List.isEmpty ctx.rerolls) then
                                h2 [] [ str "Re-roll" ]
                                form [ _method "POST"; _class "actions options-grid" ] [
                                    actionInput "reroll"
                                    for rl in ctx.rerolls do
                                        let disabled = rl.lp > ctx.lpAvailable
                                        button ([ _type "submit"; _name "reroll_id"; _value rl.id ]
                                                @ (if disabled then [ attr "disabled" "disabled" ] else [])) [
                                            str $"{rl.label} ({rl.lp} LP)"
                                        ]
                                ]
                            if not (List.isEmpty ctx.extras) then
                                h2 [] [ str "Extra actions" ]
                                form [ _method "POST"; _class "actions options-grid" ] [
                                    actionInput "extra"
                                    for ex in ctx.extras do
                                        button [ _type "submit"; _name "extra_id"; _value ex.id ] [ str ex.label ]
                                ]
                        if not (List.isEmpty ctx.choices) || (ctx.hasResult && ctx.formAction = "apply") then
                            h2 [] [ str (if ctx.formAction = "test" then "Entry test" else "Choices") ]
                            form [ _method "POST"; _class "choices-form"; attr "data-rules" ctx.formRulesJson ] [
                                actionInput ctx.formAction
                                for spec in ctx.choices do
                                    renderChoice ctx.saved spec
                                button [ _type "submit" ] [
                                    str (if ctx.formAction = "test" then "Take the entry test" else "Confirm")
                                ]
                            ]
                    ]
                ]
            ]
        ]

    // ------------------------------------------------------------------
    // Decision 1: starting attributes
    // ------------------------------------------------------------------

    /// The Decision 1 page: the starting attributes, answered not rolled.
    let attributesPage (ctx: AttributesPageContext) : XmlNode =
        html [] [
            pageHead ctx.title
            body [] [
                main [ _class "layout" ] [
                    sidebar ctx.character ctx.lpAvailable ctx.pendingLp
                    div [ _class "content" ] [
                        h1 [] [ str ctx.title ]
                        p [] [ str ctx.prompt ]
                        statusBar ctx.lpAvailable ctx.pendingLp ctx.character.age ctx.character.faction
                        yield! banner "error" ctx.error
                        p [] [ str $"Total points: {ctx.totalPoints} (initial Life points: {ctx.initialLp})" ]
                        form [ _method "POST"; _class "choices-form" ] [
                            actionInput "apply"
                            for (name, value) in ctx.attributes do
                                let current = FormData.tryGet name ctx.saved |> Option.defaultValue (string value)
                                div [ _class "choice" ] [
                                    label [] [ b [] [ str name ] ]
                                    input [ _type "number"; _name name; _min "4"; _max "6"; _value current ]
                                ]
                            button [ _type "submit" ] [ str "Confirm" ]
                        ]
                    ]
                ]
            ]
        ]

    // ------------------------------------------------------------------
    // Character sheet
    // ------------------------------------------------------------------

    /// A labelled row of the character sheet.
    let private sheetRow (label: string) (value: string) =
        tr [] [ th [] [ str label ]; td [] [ str value ] ]

    /// The character sheet.
    let characterSheet (c: Character) (derived: DerivedStats) (isDone: bool) : XmlNode =
        let attrText =
            c.attributes
            |> Map.toList
            |> List.map (fun (n, v) -> $"{n} {v}")
            |> String.concat ", "
        let skillText =
            c.skills
            |> Map.toList
            |> List.map snd
            |> List.filter (fun s -> s.expertise <> 0 || s.focus <> 0 || s.signature)
            |> List.map (fun s ->
                let sig_ = if s.signature then " (Signature)" else ""
                $"{s.name} E{s.expertise}/F{s.focus}{sig_}")
            |> String.concat ", "
        html [] [
            pageHead (if System.String.IsNullOrEmpty c.name then "Character" else c.name)
            body [] [
                main [ _class "page" ] [
                    h1 [] [ str (if System.String.IsNullOrEmpty c.name then "Unnamed" else c.name) ]
                    p [ _class "statusbar" ] [
                        a [ _href "/" ] [ str "Home" ]
                        str " | "
                        a [ _href "/export" ] [ str "Export JSON" ]
                        str " | "
                        a [ _href "/sheet.pdf" ] [ str "Sheet PDF" ]
                        str " | "
                        a [ _href "/archive/save" ] [ str "Archive character" ]
                    ]
                    if isDone then p [] [ str "The lifepath is complete." ]
                    table [ _class "sheet" ] [
                        sheetRow "Attributes" attrText
                        sheetRow "Skills" skillText
                        sheetRow "Talents" (String.concat ", " c.talents)
                        sheetRow "Languages" (String.concat ", " c.languages)
                        sheetRow "Equipment" (String.concat ", " c.equipment)
                        sheetRow "Traits" (String.concat ", " c.traits)
                        sheetRow "Faction" (c.faction |> Option.defaultValue "")
                        sheetRow "Heritage" (c.heritage |> Option.defaultValue "")
                        sheetRow "Social status" (c.socialStatus |> Option.defaultValue "")
                        sheetRow "Education" (c.education |> Option.defaultValue "")
                        sheetRow "Environment" (c.environment |> Option.defaultValue "")
                        sheetRow "Careers" (String.concat ", " c.careers)
                        sheetRow "Iconic career" (c.iconicCareer |> Option.defaultValue "")
                        sheetRow "Age" (string c.age)
                        sheetRow "Life points" (string c.lifePoints)
                        sheetRow "Chronicle points" (string c.chroniclePoints)
                        sheetRow "Earnings rating" (string c.earningsRating)
                        sheetRow "Ranged bonus" (string derived.rangedBonus)
                        sheetRow "Close combat bonus" (string derived.closeCombatBonus)
                        sheetRow "Influence" (string derived.influence)
                        sheetRow "Mental wounds" (string derived.mentalWounds)
                        sheetRow "Assets" (string derived.assets)
                    ]
                    h2 [] [ str "Background" ]
                    ul [] [ for line in c.background do li [] [ str line ] ]
                ]
            ]
        ]

    // ------------------------------------------------------------------
    // Archive pages
    // ------------------------------------------------------------------

    /// The archive list with the search form.
    let archiveList (rows: JsonArray) (q: string) (faction: string)
            (factions: string list) (error: string) : XmlNode =
        html [] [
            pageHead "Character archive"
            body [] [
                main [ _class "page" ] [
                    h1 [] [ str "Character archive" ]
                    p [ _class "statusbar" ] [ a [ _href "/" ] [ str "Home" ] ]
                    yield! banner "error" error
                    form [ _method "GET"; _action "/archive/" ] [
                        input [ _type "text"; _name "q"; _value q; attr "placeholder" "Search" ]
                        select [ _name "faction" ] [
                            yield option [ _value "" ] [ str "(all factions)" ]
                            for f in factions do
                                yield option ([ _value f ] @ (if f = faction then [ attr "selected" "selected" ] else [])) [ str f ]
                        ]
                        button [ _type "submit" ] [ str "Search" ]
                    ]
                    table [ _class "archive" ] [
                        tr [] [ th [] [ str "Name" ]; th [] [ str "Faction" ]; th [] [ str "Careers" ]; th [] [ str "Updated" ] ]
                        for item in rows do
                            match item with
                            | :? JsonObject as row ->
                                let id = Tables.getInt "id" row
                                let name = Tables.getString "name" row
                                let fac = Tables.getString "faction" row
                                let updated = Tables.getString "updated_at" row
                                let careers =
                                    match row.["careers_list"] with
                                    | :? JsonArray as arr ->
                                        arr
                                        |> Seq.choose (fun e ->
                                            match e with
                                            | :? JsonValue as v ->
                                                match v.TryGetValue<string>() with
                                                | true, s -> Some s
                                                | false, _ -> None
                                            | _ -> None)
                                        |> String.concat ", "
                                    | _ -> ""
                                tr [] [
                                    td [] [ a [ _href $"/archive/{id}" ] [ str name ] ]
                                    td [] [ str fac ]
                                    td [] [ str careers ]
                                    td [] [ str updated ]
                                ]
                            | _ -> ()
                    ]
                ]
            ]
        ]

    /// One archived character: the sheet plus the edit form.
    let archiveDetail (row: JsonObject) (c: Character) (derived: DerivedStats)
            (isDone: bool) (error: string) (saved: FormData) : XmlNode =
        let id = Tables.getInt "id" row
        let name = Tables.getString "name" row
        let field (key: string) (fieldLabel: string) =
            let current = FormData.tryGet key saved |> Option.defaultValue (Tables.getString key row)
            div [ _class "choice" ] [
                label [] [ b [] [ str fieldLabel ] ]
                input [ _type "text"; _name key; _value current ]
            ]
        html [] [
            pageHead name
            body [] [
                main [ _class "page" ] [
                    h1 [] [ str name ]
                    p [ _class "statusbar" ] [
                        a [ _href "/archive/" ] [ str "Back to archive" ]
                        str " | "
                        a [ _href $"/archive/{id}/export" ] [ str "Export JSON" ]
                    ]
                    yield! banner "error" error
                    h2 [] [ str "Edit" ]
                    form [ _method "POST"; _action $"/archive/{id}/edit" ] [
                        field "name" "Name"
                        field "faction" "Faction"
                        field "affiliation" "Affiliation"
                        field "heritage" "Heritage"
                        field "social_status" "Social status"
                        field "education" "Education"
                        field "environment" "Environment"
                        field "iconic_career" "Iconic career"
                        field "tags" "Tags"
                        field "notes" "Notes"
                        button [ _type "submit" ] [ str "Save changes" ]
                    ]
                    form [ _method "POST"; _action $"/archive/{id}/delete" ] [
                        button [ _type "submit" ] [ str "Delete" ]
                    ]
                    form [ _method "POST"; _action $"/archive/{id}/load" ] [
                        button [ _type "submit" ] [ str "Load into editor" ]
                    ]
                    h2 [] [ str "Sheet" ]
                    table [ _class "sheet" ] [
                        sheetRow "Attributes" (c.attributes |> Map.toList |> List.map (fun (n, v) -> $"{n} {v}") |> String.concat ", ")
                        sheetRow "Careers" (String.concat ", " c.careers)
                        sheetRow "Age" (string c.age)
                        sheetRow "Life points" (string c.lifePoints)
                    ]
                ]
            ]
        ]

    /// Aggregate statistics for the whole archive (CSS bar charts).
    let archiveStats (stats: JsonObject) : XmlNode =
        let pairs (key: string) : (string * int) list =
            match stats.[key] with
            | :? JsonArray as arr ->
                arr
                |> Seq.choose (fun item ->
                    match item with
                    | :? JsonArray as pair when pair.Count >= 2 ->
                        let nameNode = pair.[0]
                        let nNode = pair.[1]
                        let nameText =
                            match nameNode with
                            | :? JsonValue as v ->
                                match v.TryGetValue<string>() with
                                | true, s -> s
                                | false, _ -> ""
                            | _ -> ""
                        let n =
                            match nNode with
                            | :? JsonValue as v ->
                                match v.TryGetValue<int>() with
                                | true, i -> i
                                | false, _ -> 0
                            | _ -> 0
                        Some (nameText, n)
                    | _ -> None)
                |> Seq.toList
            | _ -> []
        let total = Tables.getInt "total" stats
        let barChart (title: string) (key: string) =
            let items = pairs key
            let maxN = items |> List.map snd |> List.fold max 0
            div [] [
                h2 [] [ str title ]
                for (name, n) in items do
                    let width = if maxN > 0 then (n * 100 / maxN) else 0
                    p [] [
                        str $"{name}: {n} "
                        span [ _class "bar"; attr "style" $"display:inline-block;width:{width}px;background:#4a6fa5;height:1em;" ] []
                    ]
            ]
        html [] [
            pageHead "Archive statistics"
            body [] [
                main [ _class "page" ] [
                    h1 [] [ str "Archive statistics" ]
                    p [ _class "statusbar" ] [ a [ _href "/archive/" ] [ str "Back to archive" ] ]
                    p [] [ str $"Total characters: {total}" ]
                    barChart "By faction" "by_faction"
                    barChart "By social status" "by_status"
                    barChart "Age bands" "age_bands"
                    barChart "Top careers" "top_careers"
                    barChart "Top talents" "top_talents"
                ]
            ]
        ]
