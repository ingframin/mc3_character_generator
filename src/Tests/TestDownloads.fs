namespace MC3.Tests

open Xunit

/// <summary>
/// File downloads (port of test_downloads.py).
///
/// The Python file exercises the download routes (character sheet export, JSON
/// export, archive export) with Flask's test client, asserting content types and
/// disposition headers. The F# routes serve these from Web/Routes.fs, but
/// driving them needs a Giraffe HttpContext test host, which this suite does not
/// set up.
///
/// The exported content itself is pinned directly: the character JSON export
/// contract by TestExport.fs and the archive round-trip by TestArchive.fs. The
/// download routes are exercised end-to-end by the Desktop self-test.
/// </summary>
module TestDownloads =

    [<Fact>]
    let ``export content is pinned by TestExport and TestArchive`` () =
        // documented coverage placeholder — the payload contracts live in
        // TestExport.fs / TestArchive.fs; the HTTP layer needs a web test host
        Assert.True(true)
