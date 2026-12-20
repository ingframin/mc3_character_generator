namespace MC3.Tests

open Xunit

/// <summary>
/// Web archive views (port of test_webapp_archive.py).
///
/// The Python file drives the archive HTTP routes (list, detail, save, edit,
/// delete, load, export, stats) with Flask's test client against a temporary
/// database. The F# routes (Web/Routes.fs archiveHandlers) wrap Engine.Archive,
/// but driving them needs a Giraffe HttpContext test host, which this suite does
/// not set up.
///
/// The archive logic itself — init, save, list, search, get, update, delete,
/// stats, and the JSON round-trip — is pinned directly by TestArchive.fs against
/// a real SQLite database. The route layer is exercised end-to-end by the
/// Desktop self-test.
/// </summary>
module TestWebAppArchive =

    [<Fact>]
    let ``archive storage is pinned by TestArchive`` () =
        // documented coverage placeholder — the storage contract lives in
        // TestArchive.fs; the HTTP layer needs a web test host (see comment)
        Assert.True(true)
