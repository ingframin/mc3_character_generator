namespace MC3.Web

open System
open System.Text.Json.Nodes
open System.Threading.Tasks
open Giraffe
open Microsoft.AspNetCore.Http
open MC3.Engine
open MC3.Engine.Decisions

/// <summary>
/// The single active lifepath session. Port of webapp/session.py.
///
/// This is a single-user desktop tool (one window, one character at a time),
/// so the web UI keeps one lifepath. The store is an in-memory dictionary keyed
/// by session id (a single well-known key for the single-user tool), making the
/// state explicit and replaceable instead of a module-level global.
/// </summary>
module Session =

    let private store = System.Collections.Concurrent.ConcurrentDictionary<string, LifepathState>()
    let private defaultKey = "default"

    /// The lifepath the web UI is currently driving, if any.
    let current () : LifepathState option =
        match store.TryGetValue(defaultKey) with
        | true, s -> Some s
        | false, _ -> None

    /// Replace the current lifepath.
    let set (state: LifepathState) : unit =
        store.[defaultKey] <- state

    /// Begin a new character and return its lifepath.
    let start (lifePoints: int) (pointBuy: bool) (free: bool) (eventPerYear: bool) : LifepathState =
        let s = Lifepath.create lifePoints pointBuy free eventPerYear
        set s
        s

    /// Clear the current lifepath.
    let reset () : unit =
        store.TryRemove(defaultKey) |> ignore

/// <summary>
/// The HTTP routes. Port of webapp/app.py and webapp/archive_views.py.
///
/// The routes only translate HTTP to and from the lifepath controller: reading
/// the posted answers (Forms), running the requested action (Actions) and
/// building the page context (Views). The rules themselves are in the engine.
/// </summary>
module Routes =

    // ------------------------------------------------------------------
    // Form reading
    // ------------------------------------------------------------------

    /// Read the posted form as a FormData (field name -&gt; every value).
    let private readForm (ctx: HttpContext) : Task<FormData> =
        task {
            let! collection = ctx.Request.ReadFormAsync()
            return
                collection
                |> Seq.map (fun kvp -> kvp.Key, kvp.Value |> Seq.toList)
                |> Map.ofSeq
        }

    /// The decision context for the current step.
    let private ctxOf (state: LifepathState) : DecisionContext =
        { character = state.character
          state = state.currentState
          rng = state.rng
          initialLp = state.initialLp }

    // ------------------------------------------------------------------
    // Page context builders (port of the _*_context helpers in app.py)
    // ------------------------------------------------------------------

    /// The browser-side rules JSON (exclusive pairs and the Life point total),
    /// from the choice specs themselves.
    let private formRulesJson (state: LifepathState) (choices: ChoiceSpec list) : string =
        let obj = JsonObject()
        let pairs = Choices.exclusivePairs choices
        if not (List.isEmpty pairs) then
            let arr = JsonArray()
            pairs
            |> List.iter (fun (a, b) ->
                let pair = JsonArray()
                pair.Add(JsonValue.Create(a) :> JsonNode)
                pair.Add(JsonValue.Create(b) :> JsonNode)
                arr.Add(pair))
            obj.["exclude_pairs"] <- arr
        if not (Map.isEmpty (Choices.budgetGroups choices)) then
            obj.["lp_total"] <- JsonValue.Create(Lifepath.lpAvailable state) :> JsonNode
        obj.ToJsonString()

    /// Build the decision-page context. A decision query that hits a data gap
    /// is shown as the page's error; the rest of the step still renders (the
    /// page survives a data gap instead of returning a 500).
    let private buildDecisionContext (state: LifepathState) (error: string)
            (saved: FormData) (notice: string option) : Views.DecisionPageContext =
        let decision = state.currentDecision.Value
        let c = state.character
        let dctx = ctxOf state
        let failures = ResizeArray<string>()
        let query (call: unit -> 'a) (defaultValue: 'a) (when': bool) : 'a =
            if not when' then defaultValue
            else
                try call ()
                with
                | :? DecisionException as ex -> failures.Add(ex.Message); defaultValue
                | :? ArgumentException as ex -> failures.Add(ex.Message); defaultValue
        let picking = Decision.isPendingPick decision dctx
        let hasResult = state.currentState.result.IsSome
        let choices =
            query (fun () -> decision.choices |> Option.map (fun f -> f dctx) |> Option.defaultValue []) []
                ((hasResult || decision.key = "d8") && not picking)
        let underTest =
            decision.key = "iconic" && hasResult
            && (state.currentState.result
                |> Option.exists (fun r -> Tables.getString "stage" r = "test"))
        let optionsHeading =
            if picking then decision.pendingPrompt
            elif c.free then "Choose freely (the free method costs no Life points)"
            else "Or spend Life points"
        let resultLines = query (fun () -> Decision.resultLines state.currentState) [] true
        let options =
            query (fun () -> Decision.getOptions decision dctx) [] (not hasResult || picking)
        let canRoll = decision.canRoll && not c.free && not hasResult
        let rerolls =
            query (fun () -> decision.rerolls |> Option.map (fun f -> f dctx) |> Option.defaultValue []) []
                (hasResult && not picking)
        let extras =
            query (fun () -> decision.extraActions |> Option.map (fun f -> f dctx) |> Option.defaultValue []) [] true
        let testInfo =
            state.currentState.result
            |> Option.bind (fun r ->
                match r.["test"] with
                | :? JsonObject as t -> Some t
                | _ -> None)
        let formAction = if underTest then "test" elif picking then "" else "apply"
        let shownError =
            if not (System.String.IsNullOrEmpty error) then error
            elif failures.Count > 0 then failures.[0]
            else ""
        { title = decision.title
          prompt = decision.prompt
          lpAvailable = Lifepath.lpAvailable state
          pendingLp = state.currentState.pendingLp
          character = c
          resultLines = resultLines
          hasResult = hasResult
          options = options
          optionsHeading = optionsHeading
          picking = picking
          free = c.free
          canRoll = canRoll
          rollCost = Lifepath.rollCost state
          rerolls = rerolls
          extras = extras
          choices = choices
          testInfo = testInfo
          error = shownError
          notice = notice
          formAction = formAction
          isDone = state.isDone
          saved = saved
          formRulesJson = formRulesJson state choices }

    /// Build the Decision 1 (starting attributes) page context.
    let private buildAttributesContext (state: LifepathState) (error: string)
            (saved: FormData) : Views.AttributesPageContext =
        let decision = state.currentDecision.Value
        let c = state.character
        let prompt =
            if c.free then
                "All attributes start at 5. Lower attributes (to 4) to raise others: the free method has no Life points, so the total must be exactly 40 and no attribute may start above 6."
            else decision.prompt
        { title = decision.title
          prompt = prompt
          attributes = c.attributes |> Map.toList
          totalPoints = c.attributes |> Map.toList |> List.sumBy snd
          initialLp = state.initialLp
          free = c.free
          saved = saved
          error = error
          lpAvailable = Lifepath.lpAvailable state
          pendingLp = state.currentState.pendingLp
          character = c
          nextOk = not (List.isEmpty state.history) }

    // ------------------------------------------------------------------
    // Rendering helpers
    // ------------------------------------------------------------------

    /// Render the decision page (or the attributes page for Decision 1). Pops
    /// the pending notice so it is shown once.
    let private renderDecision (state: LifepathState) (error: string)
            (saved: FormData) : HttpHandler =
        let notice, state' = Lifepath.popNotice state
        Session.set state'
        let decision = state'.currentDecision.Value
        if decision.key = "d1" then
            htmlView (Views.attributesPage (buildAttributesContext state' error saved))
        else
            htmlView (Views.decisionPage (buildDecisionContext state' error saved notice))

    /// The answers of a rejected submit, so the form is not reset.
    let private postedAnswers (state: LifepathState) (form: FormData) : FormData =
        let decision = state.currentDecision.Value
        if decision.answersAttributes then
            state.character.attributes
            |> Map.map (fun name _ -> FormData.get name form)
            |> Map.toList
            |> FormData.ofSingles
        else
            form

    // ------------------------------------------------------------------
    // Route handlers
    // ------------------------------------------------------------------

    let private homeHandler (desktopMode: bool) : HttpHandler =
        htmlView (Views.homePage desktopMode)

    let private startHandler (lifePoints: int) (pointBuy: bool) (free: bool) : HttpHandler =
        fun next ctx ->
            task {
                // The starting screen's checkbox: the optional rule of one
                // full career event per year spent in a career.
                let eventPerYear =
                    match ctx.Request.Query.["event_per_year"] with
                    | values when values.Count > 0 -> values.[0] = "1"
                    | _ -> false
                Session.start lifePoints pointBuy free eventPerYear |> ignore
                return! (redirectTo false "/decision/d1") next ctx
            }

    /// The lifepath step page: GET renders, POST dispatches an action.
    let private decisionHandler (key: string) : HttpHandler =
        fun next ctx ->
            task {
                match Session.current () with
                | None ->
                    return! (redirectTo false "/") next ctx
                | Some state ->
                    let currentKey = state.currentDecision |> Option.map (fun d -> d.key)
                    if currentKey <> Some key then
                        if state.isDone then
                            return! (redirectTo false "/character") next ctx
                        else
                            match currentKey with
                            | Some k -> return! (redirectTo false $"/decision/{k}") next ctx
                            | None -> return! (redirectTo false "/character") next ctx
                    else
                        if ctx.Request.Method = "POST" then
                            let! form = readForm ctx
                            let action = FormData.tryGet "action" form
                            try
                                let advanced, state' = Actions.dispatch state action form
                                Session.set state'
                                if advanced then
                                    if state'.isDone then
                                        return! (redirectTo false "/character") next ctx
                                    else
                                        let nextKey = state'.currentDecision.Value.key
                                        return! (redirectTo false $"/decision/{nextKey}") next ctx
                                else
                                    // a roll, pick, re-roll, extra or passed test:
                                    // show the new result on the same page
                                    return! renderDecision state' "" FormData.empty next ctx
                            with
                            | :? DecisionException as ex ->
                                let saved =
                                    if action = Some "apply" then
                                        try postedAnswers state form
                                        with :? DecisionException -> FormData.empty
                                    else FormData.empty
                                return! renderDecision state ex.Message saved next ctx
                        else
                            return! renderDecision state "" FormData.empty next ctx
            }

    let private undoHandler : HttpHandler =
        fun next ctx ->
            task {
                match Session.current () with
                | None -> return! (redirectTo false "/") next ctx
                | Some state ->
                    let state' = Lifepath.undo state
                    Session.set state'
                    if state'.isDone || state'.currentDecision.IsNone then
                        return! (redirectTo false "/character") next ctx
                    else
                        return! (redirectTo false $"/decision/{state'.currentDecision.Value.key}") next ctx
            }

    let private characterHandler : HttpHandler =
        fun next ctx ->
            match Session.current () with
            | None -> (redirectTo false "/") next ctx
            | Some state ->
                let derived = DerivedStats.derive state.character
                htmlView (Views.characterSheet state.character derived state.isDone) next ctx

    /// A safe attachment name from a character's name.
    let private downloadName (name: string) : string =
        let cleaned =
            name
            |> Seq.map (fun ch ->
                if Char.IsLetterOrDigit ch || ch = '-' || ch = '_' then ch else '_')
            |> Seq.toArray
            |> String
        let trimmed = cleaned.Trim('_')
        if String.IsNullOrEmpty trimmed then "character" else trimmed

    let private exportHandler : HttpHandler =
        fun next ctx ->
            match Session.current () with
            | None -> (redirectTo false "/") next ctx
            | Some state ->
                let json = (Lifepath.toDict state).ToJsonString()
                let filename = downloadName state.character.name + ".json"
                ctx.SetContentType("application/json")
                ctx.SetHttpHeader("Content-Disposition", $"attachment; filename=\"{filename}\"")
                ctx.WriteTextAsync(json) |> ignore
                (text json) next ctx

    let private pdfHandler : HttpHandler =
        fun next ctx ->
            match Session.current () with
            | None -> (redirectTo false "/") next ctx
            | Some state ->
                let pdfBytes = PdfSheet.renderPdf state.character
                let filename = downloadName state.character.name + ".pdf"
                ctx.SetContentType("application/pdf")
                ctx.SetHttpHeader("Content-Disposition", $"attachment; filename=\"{filename}\"")
                task {
                    do! ctx.Response.Body.WriteAsync(pdfBytes).AsTask()
                    return Some ctx
                }

    // ------------------------------------------------------------------
    // Archive handlers
    // ------------------------------------------------------------------

    /// Rebuild an archived character's lifepath (deterministic replay) with the
    /// archived columns overlaid so edits made in the archive show.
    let private archivedLifepath (row: JsonObject) : LifepathState =
        let jsonData =
            match row.["json_data"] with
            | :? JsonObject as j -> j
            | _ -> decisionError "Archived character has no readable data."
        let state = Lifepath.fromDict jsonData
        let character' = Archive.applyArchiveColumns state.character row
        { state with character = character' }

    let private archiveListHandler : HttpHandler =
        fun next ctx ->
            let q = ctx.Request.Query.["q"].ToString().Trim()
            let faction = ctx.Request.Query.["faction"].ToString().Trim()
            let rows = Archive.search q faction
            htmlView (Views.archiveList rows q faction (Archive.factionFilter ()) "") next ctx

    let private archiveSaveHandler : HttpHandler =
        fun next ctx ->
            task {
                match Session.current () with
                | None -> return! (redirectTo false "/") next ctx
                | Some state ->
                    let cid = Archive.save state None "" ""
                    return! (redirectTo false $"/archive/{cid}") next ctx
            }

    let private archiveStatsHandler : HttpHandler =
        htmlView (Views.archiveStats (Archive.stats ()))

    let private archiveDetailHandler (cid: int) : HttpHandler =
        fun next ctx ->
            try
                let row = Archive.get cid
                let state = archivedLifepath row
                let derived = DerivedStats.derive state.character
                htmlView (Views.archiveDetail row state.character derived state.isDone "" FormData.empty) next ctx
            with
            | :? DecisionException as ex ->
                let rows = Archive.list ()
                htmlView (Views.archiveList rows "" "" (Archive.factionFilter ()) ex.Message) next ctx

    let private archiveEditHandler (cid: int) : HttpHandler =
        fun next ctx ->
            task {
                let! form = readForm ctx
                let fields =
                    [ "name"; "faction"; "affiliation"; "heritage"; "social_status"
                      "education"; "environment"; "iconic_career"; "tags"; "notes"
                      "age"; "life_points"; "chronicle_points"; "earnings_rating" ]
                    |> List.map (fun k -> k, FormData.get k form)
                    |> Map.ofList
                try
                    let row = Archive.update cid fields
                    return! (redirectTo false $"/archive/{cid}") next ctx
                with
                | :? DecisionException as ex ->
                    try
                        let row = Archive.get cid
                        let state = archivedLifepath row
                        let derived = DerivedStats.derive state.character
                        return! htmlView (Views.archiveDetail row state.character derived state.isDone ex.Message form) next ctx
                    with
                    | :? DecisionException ->
                        return! (redirectTo false "/archive/") next ctx
            }

    let private archiveDeleteHandler (cid: int) : HttpHandler =
        fun next ctx ->
            task {
                try Archive.delete cid
                with :? DecisionException -> ()
                return! (redirectTo false "/archive/") next ctx
            }

    let private archiveLoadHandler (cid: int) : HttpHandler =
        fun next ctx ->
            task {
                try
                    let row = Archive.get cid
                    Session.set (archivedLifepath row)
                    return! (redirectTo false "/character") next ctx
                with
                | :? DecisionException ->
                    return! (redirectTo false "/archive/") next ctx
            }

    let private archiveExportHandler (cid: int) : HttpHandler =
        fun next ctx ->
            try
                let row = Archive.get cid
                let jsonData =
                    match row.["json_data"] with
                    | :? JsonObject as j -> j.ToJsonString()
                    | _ -> "{}"
                let filename = downloadName (Tables.getString "name" row) + ".json"
                ctx.SetContentType("application/json")
                ctx.SetHttpHeader("Content-Disposition", $"attachment; filename=\"{filename}\"")
                (text jsonData) next ctx
            with
            | :? DecisionException as ex ->
                (setStatusCode 404 >=> text ex.Message) next ctx

    // ------------------------------------------------------------------
    // The route table
    // ------------------------------------------------------------------

    /// The full web application route table. desktopMode adds the Close button
    /// and the /close route (used by the desktop shell).
    let webApp (desktopMode: bool) : HttpHandler =
        choose [
            route "/" >=> homeHandler desktopMode
            route "/standard_generation" >=> startHandler 5 false false
            route "/points_system" >=> startHandler 12 true false
            route "/free_character" >=> startHandler 0 false true
            routef "/decision/%s" decisionHandler
            route "/undo" >=> undoHandler
            route "/character" >=> characterHandler
            route "/export" >=> exportHandler
            route "/sheet.pdf" >=> pdfHandler
            route "/archive" >=> archiveListHandler
            route "/archive/" >=> archiveListHandler
            route "/archive/save" >=> archiveSaveHandler
            route "/archive/stats" >=> archiveStatsHandler
            routef "/archive/%i" archiveDetailHandler
            routef "/archive/%i/edit" (archiveEditHandler)
            routef "/archive/%i/delete" (archiveDeleteHandler)
            routef "/archive/%i/load" (archiveLoadHandler)
            routef "/archive/%i/export" (archiveExportHandler)
            if desktopMode then
                route "/close" >=> (fun next ctx ->
                    // the desktop shell hosts the shutdown; here we just go home
                    (redirectTo false "/") next ctx)
        ]
