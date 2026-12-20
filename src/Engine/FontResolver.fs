namespace MC3.Engine

open System
open System.IO
open System.Reflection
open PdfSharp.Fonts

/// <summary>
/// Font resolver that serves embedded Liberation Sans fonts.
///
/// Liberation Sans is metric-compatible with Arial and licensed under the
/// SIL Open Font License, allowing redistribution. Embedding the fonts
/// guarantees consistent PDF rendering on all platforms (Windows, Linux,
/// macOS) without requiring any system font installation.
///
/// The fonts are stored as embedded resources in the Engine assembly.
/// </summary>
module FontResolver =

    let private assembly = typeof<Character>.Assembly

    /// Load an embedded font file as a byte array.
    let private loadFont (resourceName: string) : byte array =
        use stream = assembly.GetManifestResourceStream(resourceName)
        if isNull stream then
            failwith $"Embedded font resource not found: {resourceName}"
        use ms = new MemoryStream()
        stream.CopyTo(ms)
        ms.ToArray()

    // Lazy-loaded font data (loaded once, cached)
    let private regularFont = lazy (loadFont "Engine.Fonts.LiberationSans-Regular.ttf")
    let private boldFont = lazy (loadFont "Engine.Fonts.LiberationSans-Bold.ttf")
    let private italicFont = lazy (loadFont "Engine.Fonts.LiberationSans-Italic.ttf")
    let private boldItalicFont = lazy (loadFont "Engine.Fonts.LiberationSans-BoldItalic.ttf")

    /// The font family name used throughout the PDF generator.
    let familyName = "Liberation Sans"

    /// IFontResolver implementation serving the embedded Liberation Sans fonts.
    type EmbeddedFontResolver() =
        interface IFontResolver with
            member _.ResolveTypeface(familyName: string, bold: bool, italic: bool) : FontResolverInfo =
                // Only handle our embedded family; return null for others
                // so the fallback resolver can handle them.
                if not (familyName.Equals("Liberation Sans", StringComparison.OrdinalIgnoreCase)) then
                    null
                else
                    let faceName =
                        match bold, italic with
                        | false, false -> "LiberationSans-Regular"
                        | true, false -> "LiberationSans-Bold"
                        | false, true -> "LiberationSans-Italic"
                        | true, true -> "LiberationSans-BoldItalic"
                    FontResolverInfo(faceName)

            member _.GetFont(faceName: string) : byte array =
                match faceName with
                | "LiberationSans-Regular" -> regularFont.Value
                | "LiberationSans-Bold" -> boldFont.Value
                | "LiberationSans-Italic" -> italicFont.Value
                | "LiberationSans-BoldItalic" -> boldItalicFont.Value
                | _ -> null

    /// Register the embedded font resolver with PDFsharp.
    /// Must be called before creating any XFont instances.
    /// Safe to call multiple times (idempotent).
    let mutable private registered = false

    let register () : unit =
        if not registered then
            GlobalFontSettings.FontResolver <- EmbeddedFontResolver()
            registered <- true