namespace MC3.Desktop

open System
open System.IO
open System.Text.Json.Nodes
open Giraffe
open Microsoft.AspNetCore.Builder
open Microsoft.AspNetCore.Hosting
open Microsoft.Extensions.DependencyInjection
open Microsoft.Extensions.FileProviders
open MC3.Engine
open MC3.Engine.Decisions
open MC3.Web

/// <summary>
/// Desktop application: the Giraffe web app in a Photino window. Port of
/// desktop_app.py.
///
/// This is an alternative to running the web app in a normal browser: the
/// server starts on a free port and opens in a Photino window without an
/// address bar; closing the window shuts the application down.
///
/// --selftest drives a complete character through the engine (the same commands
/// the web routes issue), without opening any window — the cheapest full-stack
/// smoke test, also used to check a published build:
///     dotnet run --project src/Desktop -- --selftest
/// </summary>
module Program =

    let private ctxOf (s: LifepathState) : DecisionContext =
        { character = s.character
          state = s.currentState
          rng = s.rng
          initialLp = s.initialLp }

    // ------------------------------------------------------------------
    // Self-test: an automated play-through
    // ------------------------------------------------------------------

    /// Build valid answers for a step's choice specs, the way the Python
    /// self-test did: the first options for a select, up to `count` for a
    /// multi, 0 for a number; then re-pick any spec that must differ from
    /// another (distinctFrom) so the two answers are not equal.
    let private autoChoices (decision: Decision) (ctx: DecisionContext) : Map<string, JsonNode> =
        let specs = decision.choices |> Option.map (fun f -> f ctx) |> Option.defaultValue []
        let selected = System.Collections.Generic.Dictionary<string, string>()
        let multiSelected = System.Collections.Generic.Dictionary<string, string list>()
        for spec in specs do
            match spec.kind with
            | ChoiceKind.Multi ->
                let n = match spec.count with Some c when c > 0 -> c | _ -> 1
                let picked = spec.options |> List.truncate (min n (List.length spec.options))
                multiSelected.[spec.name] <- picked
            | ChoiceKind.Number ->
                selected.[spec.name] <- "0"
            | ChoiceKind.Select ->
                match spec.options with
                | o :: _ -> selected.[spec.name] <- o
                | [] -> ()
            | ChoiceKind.Text -> ()
        // re-pick any spec that must differ from another so the two differ
        for spec in specs do
            match spec.distinctFrom with
            | Some other ->
                let aOk, a = selected.TryGetValue(spec.name)
                let bOk, b = selected.TryGetValue(other)
                if aOk && bOk && a = b then
                    match spec.options |> List.tryFind (fun o -> o <> b) with
                    | Some o -> selected.[spec.name] <- o
                    | None -> ()
            | None -> ()
        let result = ResizeArray<string * JsonNode>()
        for spec in specs do
            match spec.kind with
            | ChoiceKind.Multi ->
                let arr = JsonArray()
                let ok, vals = multiSelected.TryGetValue(spec.name)
                if ok then
                    vals |> List.iter (fun v -> arr.Add(JsonValue.Create(v) :> JsonNode))
                result.Add((spec.name, arr :> JsonNode))
            | ChoiceKind.Number ->
                let ok, v = selected.TryGetValue(spec.name)
                if ok then
                    match Int32.TryParse(v) with
                    | true, i -> result.Add((spec.name, JsonValue.Create(i) :> JsonNode))
                    | false, _ -> result.Add((spec.name, JsonValue.Create(v) :> JsonNode))
            | _ ->
                let ok, v = selected.TryGetValue(spec.name)
                if ok then result.Add((spec.name, JsonValue.Create(v) :> JsonNode))
        Map.ofSeq result

    /// Advance one step of the play-through.
    let private autoStep (s: LifepathState) : LifepathState =
        let decision = s.currentDecision.Value
        if decision.key = "hub" then
            let options = Decision.getOptions decision (ctxOf s)
            let target = if List.length s.character.careers < 2 then "career" else "d8"
            let opt =
                options
                |> List.tryFind (fun o -> o.id = target)
                |> Option.orElseWith (fun () -> List.tryHead options)
            match opt with
            | Some o -> Lifepath.applyCurrent (Lifepath.claimOption s o.id) Map.empty None
            | None -> s
        elif decision.answersAttributes then
            Lifepath.applyCurrent s Map.empty (Some s.character.attributes)
        else
            // ensure a result exists: roll when possible, else pick the first option
            let s1 =
                if s.currentState.result.IsNone && decision.canRoll && not s.free then
                    try Lifepath.rollCurrent s
                    with :? DecisionException -> s
                else s
            let s2 =
                if s1.currentState.result.IsNone then
                    match Decision.getOptions decision (ctxOf s1) |> List.tryHead with
                    | Some o ->
                        try Lifepath.claimOption s1 o.id
                        with :? DecisionException -> s1
                    | None -> s1
                else s1
            let choices = autoChoices decision (ctxOf s2)
            Lifepath.applyCurrent s2 choices None

    /// Complete character creation through the engine, no window. Returns the
    /// summary line (also printed by --selftest).
    let selftest () : string =
        let s0 = Lifepath.create 5 false false
        let mutable s = s0
        let mutable guard = 0
        while not s.isDone && guard < 200 do
            guard <- guard + 1
            s <- autoStep s
        if not s.isDone then
            let stuckOn = s.currentDecision |> Option.map (fun d -> d.key) |> Option.defaultValue "?"
            failwith $"selftest did not finish (stuck on {stuckOn})"
        let c = s.character
        let name = if String.IsNullOrEmpty c.name then "unnamed" else c.name
        let faction = c.faction |> Option.defaultValue "None"
        let careers = String.concat ", " c.careers
        $"selftest OK: {name}, faction {faction}, age {c.age}, careers: {careers}"

    // ------------------------------------------------------------------
    // Photino window hosting the web app
    // ------------------------------------------------------------------

    /// A free TCP port on the loopback interface.
    let private freePort () : int =
        let listener = System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback, 0)
        listener.Start()
        let port = (listener.LocalEndpoint :?> System.Net.IPEndPoint).Port
        listener.Stop()
        port

    /// Build and start the web app on a free port; returns (app, url).
    let private startServer () : WebApplication * string =
        let port = freePort ()
        let url = $"http://127.0.0.1:{port}"
        let builder = WebApplication.CreateBuilder()
        builder.Services.AddGiraffe() |> ignore
        builder.WebHost.UseUrls(url) |> ignore
        let app = builder.Build()
        let assetsPath = Path.Combine(AppContext.BaseDirectory, "assets")
        if Directory.Exists(assetsPath) then
            app.UseStaticFiles(
                StaticFileOptions(
                    FileProvider = PhysicalFileProvider(assetsPath),
                    RequestPath = "/assets"))
            |> ignore
        app.UseGiraffe(Routes.webApp true) |> ignore
        app.StartAsync().GetAwaiter().GetResult() |> ignore
        app, url

    /// Run the desktop window (Photino) wrapping the web app.
    let private runWindow () : unit =
        let app, url = startServer ()
        // Photino.NET requires StartUrl to be set BEFORE WaitForClose().
        // Load() is for navigating an already-created window; StartUrl is the
        // initial URL the browser control navigates to on startup. Without it,
        // WaitForClose() throws ArgumentException and the app exits silently.
        let window = new Photino.NET.PhotinoWindow()
        window.StartUrl <- url
        window.Title <- "Mutant Chronicles 3rd edition - Character Generator"
        window.Width <- 1150
        window.Height <- 820
        window.Centered <- true
        window.WaitForClose()
        app.StopAsync().GetAwaiter().GetResult() |> ignore

    [<EntryPoint>]
    let main args =
        if args |> Array.contains "--selftest" then
            let result = selftest ()
            Console.Out.WriteLine(result)
            0
        else
            runWindow ()
            0
