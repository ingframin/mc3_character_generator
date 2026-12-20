namespace MC3.Desktop

open System
open System.IO
open System.Text.Json.Nodes
open System.Drawing
open System.Windows.Forms
open Giraffe
open Microsoft.AspNetCore.Builder
open Microsoft.AspNetCore.Hosting
open Microsoft.Extensions.DependencyInjection
open Microsoft.Extensions.FileProviders
open Microsoft.Web.WebView2.Core
open MC3.Engine
open MC3.Engine.Decisions
open MC3.Web

/// <summary>
/// Desktop application: the Giraffe web app in a native WinForms window
/// hosting a WebView2 controller. Port of desktop_app.py.
///
/// This is an alternative to running the web app in a normal browser: the
/// server starts on a free port and opens in a borderless WebView2 window
/// without an address bar; closing the window shuts the application down.
///
/// Uses the raw CoreWebView2Controller (not the WinForms WebView2 control)
/// because the control wrapper and Photino.NET both fail to render on some
/// Windows 11 Insider builds (black window). The raw controller works.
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
    // WebView2 window hosting the web app
    // ------------------------------------------------------------------

    /// A free TCP port on the loopback interface.
    let private freePort () : int =
        let listener = System.Net.Sockets.TcpListener(System.Net.IPAddress.Loopback, 0)
        listener.Start()
        let port = (listener.LocalEndpoint :?> System.Net.IPEndPoint).Port
        listener.Stop()
        port

    /// Build the web app on a free port without starting it; returns (app, url).
    let private buildServer () : WebApplication * string =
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
        app, url

    /// Run the desktop window (WinForms + WebView2) wrapping the web app.
    let private runWindow () : unit =
        let app, url = buildServer ()
        // Start the server without blocking the main thread.
        app.StartAsync() |> ignore

        Application.EnableVisualStyles()
        Application.SetCompatibleTextRenderingDefault(false)
        use form = new Form()
        form.Text <- "Mutant Chronicles 3rd edition - Character Generator"
        form.Width <- 1150
        form.Height <- 820
        form.StartPosition <- FormStartPosition.CenterScreen

        let mutable controller : CoreWebView2Controller option = None
        let mutable closing = false

        let initWebView () =
            task {
                try
                    let userDataFolder =
                        Path.Combine(
                            Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                            "mc3_character_generator",
                            "webview2_profile")
                    Directory.CreateDirectory(userDataFolder) |> ignore
                    let! env =
                        CoreWebView2Environment.CreateAsync(
                            browserExecutableFolder = null,
                            userDataFolder = userDataFolder,
                            options = CoreWebView2EnvironmentOptions())
                    // Bail out if the form started closing during init
                    if closing then return ()
                    let! ctrl =
                        env.CreateCoreWebView2ControllerAsync(form.Handle)
                    if closing then
                        ctrl.Close()
                        return ()
                    controller <- Some ctrl
                    ctrl.Bounds <- Rectangle(0, 0, form.ClientSize.Width, form.ClientSize.Height)
                    ctrl.IsVisible <- true
                    ctrl.CoreWebView2.Navigate(url)
                with ex ->
                    if not closing then
                        MessageBox.Show(
                            $"Failed to initialize WebView2:\n{ex.Message}\n\n" +
                            "Make sure the Microsoft Edge WebView2 Runtime is installed.",
                            "WebView2 Error",
                            MessageBoxButtons.OK,
                            MessageBoxIcon.Error)
                        |> ignore
                        form.Close()
            }
            |> ignore

        form.Shown.Add(fun _ -> initWebView ())
        form.Resize.Add(fun _ ->
            if not closing then
                match controller with
                | Some ctrl ->
                    ctrl.Bounds <- Rectangle(0, 0, form.ClientSize.Width, form.ClientSize.Height)
                | None -> ())
        // Close the controller while the handle is still valid (FormClosing,
        // not FormClosed — the HWND is already destroyed by FormClosed).
        form.FormClosing.Add(fun _ ->
            closing <- true
            controller |> Option.iter (fun ctrl ->
                try ctrl.Close() with _ -> ())
            controller <- None)
        // Stop the server without blocking the UI thread.
        form.FormClosed.Add(fun _ ->
            app.StopAsync() |> ignore)

        Application.Run(form)

    [<EntryPoint>]
    [<STAThread>]
    let main args =
        if args |> Array.contains "--selftest" then
            let result = selftest ()
            Console.Out.WriteLine(result)
            0
        else
            runWindow ()
            0
