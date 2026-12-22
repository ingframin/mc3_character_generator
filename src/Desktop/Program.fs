namespace MC3.Desktop

open System
open System.Diagnostics
open System.IO
open System.Runtime.InteropServices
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
/// Desktop application: the Giraffe web app opened in a Chromium browser
/// window (app mode, no address bar). Port of desktop_app.py.
///
/// This is an alternative to running the web app in a normal browser: the
/// server starts on a free port and opens in a Chromium app window; closing
/// the window shuts the application down. Works on Windows, Linux and macOS.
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
            | ChoiceKind.Note -> ()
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
        let s0 = Lifepath.create 5 false false false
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
    // Browser launcher: opens the web app in a Chromium app window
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

    /// Candidate Chromium-based browser paths for the current OS.
    /// Port of _browser_candidates() from desktop_app.py.
    let private browserCandidates () : string list =
        if RuntimeInformation.IsOSPlatform(OSPlatform.Windows) then
            let pf = Environment.GetEnvironmentVariable("ProgramFiles")
            let pfx86 = Environment.GetEnvironmentVariable("ProgramFiles(x86)")
            let local = Environment.GetEnvironmentVariable("LOCALAPPDATA")
            [ yield! [ pf; pfx86; local ]
              |> List.choose (Option.ofObj)
              |> List.collect (fun baseDir ->
                  [ Path.Combine(baseDir, "Microsoft", "Edge", "Application", "msedge.exe")
                    Path.Combine(baseDir, "Google", "Chrome", "Application", "chrome.exe")
                    Path.Combine(baseDir, "BraveSoftware", "Brave-Browser", "Application", "brave.exe") ])
            ] |> List.distinct
        elif RuntimeInformation.IsOSPlatform(OSPlatform.Linux) then
            // Check common install locations and PATH
            let pathDirs =
                (Environment.GetEnvironmentVariable("PATH")
                 |> Option.ofObj
                 |> Option.defaultValue "")
                    .Split(':', StringSplitOptions.RemoveEmptyEntries)
            let names = [ "chromium"; "chromium-browser"; "google-chrome"
                          "google-chrome-stable"; "brave-browser"; "brave" ]
            [ for dir in pathDirs do
              for name in names do
                  yield Path.Combine(dir, name) ]
            @ [ "/usr/bin/chromium"; "/usr/bin/chromium-browser"
                "/usr/bin/google-chrome"; "/usr/bin/google-chrome-stable"
                "/usr/bin/brave-browser"; "/snap/bin/chromium"
                "/opt/google/chrome/chrome" ]
        elif RuntimeInformation.IsOSPlatform(OSPlatform.OSX) then
            [ "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
              "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"
              "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser"
              "/Applications/Chromium.app/Contents/MacOS/Chromium" ]
        else
            []

    /// Find an installed Chromium-based browser, or None.
    let private findBrowser () : string option =
        browserCandidates ()
        |> List.tryFind File.Exists

    /// Open a URL in a browser. If a Chromium browser is found, use app mode
    /// (--app=URL, no address bar/tabs). Otherwise fall back to the OS default
    /// browser. Returns the browser process if one was started directly.
    let private openBrowser (url: string) : Process option =
        match findBrowser () with
        | Some browserPath ->
            let psi = ProcessStartInfo()
            psi.FileName <- browserPath
            // Use ArgumentList (not Arguments) — Arguments mangles URLs
            // containing :// and :port separators.
            // --user-data-dir creates an isolated profile so app mode works
            // even when the browser is already running (otherwise the URL
            // just opens as a tab in the existing session).
            let profileDir =
                Path.Combine(Path.GetTempPath(), "mc3_browser_profile")
            Directory.CreateDirectory(profileDir) |> ignore
            psi.ArgumentList.Add($"--user-data-dir={profileDir}")
            psi.ArgumentList.Add($"--app={url}")
            psi.ArgumentList.Add("--new-window")
            psi.UseShellExecute <- false
            try
                Process.Start(psi) |> Some
            with ex ->
                eprintfn $"Failed to launch {browserPath}: {ex.Message}"
                None
        | None ->
            // Fall back to the OS default browser
            eprintfn "No Chromium browser found; opening in default browser."
            try
                let psi = ProcessStartInfo()
                psi.FileName <- url
                psi.UseShellExecute <- true
                Process.Start(psi) |> Some
            with ex ->
                eprintfn $"Failed to open browser: {ex.Message}"
                None

    /// Wait until the server responds to HTTP requests (or timeout).
    let private waitForServer (url: string) (timeoutMs: int) : bool =
        use client = new System.Net.Http.HttpClient()
        client.Timeout <- TimeSpan.FromMilliseconds(2000.0)
        let sw = System.Diagnostics.Stopwatch.StartNew()
        let mutable ready = false
        while not ready && sw.ElapsedMilliseconds < int64 timeoutMs do
            try
                let resp = client.GetAsync(url).GetAwaiter().GetResult()
                ready <- resp.IsSuccessStatusCode
            with _ ->
                System.Threading.Thread.Sleep(100)
        ready

    /// Run the desktop app: start the server, open the browser, wait for
    /// the browser window to close, then shut down.
    let private runBrowser () : unit =
        let app, url = buildServer ()
        app.StartAsync().GetAwaiter().GetResult() |> ignore

        // Wait for the server to actually accept connections before
        // opening the browser — StartAsync returns before Kestrel is ready.
        if not (waitForServer url 10000) then
            eprintfn $"Server did not become ready at {url} within 10s."
            app.StopAsync().GetAwaiter().GetResult() |> ignore
            failwith "Server startup timeout"

        eprintfn $"Server listening on {url}"

        match openBrowser url with
        | Some proc ->
            // Wait for the browser process to exit (window closed)
            proc.WaitForExit()
        | None ->
            // No process to wait on; wait for Ctrl+C
            eprintfn "Press Ctrl+C to exit."
            while true do
                System.Threading.Thread.Sleep(1000)

        app.StopAsync().GetAwaiter().GetResult() |> ignore

    [<EntryPoint>]
    let main args =
        if args |> Array.contains "--selftest" then
            let result = selftest ()
            Console.Out.WriteLine(result)
            0
        else
            runBrowser ()
            0
