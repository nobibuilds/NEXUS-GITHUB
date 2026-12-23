param([switch]$Probe, [string]$Phrase = 'Hey Nexus')
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$english = [System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
    Where-Object { $_.Culture.TwoLetterISOLanguageName -eq 'en' } | Select-Object -First 1
if (!$english) { exit 2 }
if ($Probe) { exit 0 }
$engine = [System.Speech.Recognition.SpeechRecognitionEngine]::new($english)
$stream = $null
try {
    $grammar = [System.Speech.Recognition.GrammarBuilder]::new()
    $grammar.Culture = $english.Culture
    $grammar.Append($Phrase)
    $engine.LoadGrammar([System.Speech.Recognition.Grammar]::new($grammar))
    $engine.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    $bytes = [Convert]::FromBase64String([Console]::In.ReadToEnd())
    $stream = [IO.MemoryStream]::new($bytes)
    $format = [System.Speech.AudioFormat.SpeechAudioFormatInfo]::new(16000,16,1)
    $engine.SetInputToAudioStream($stream,$format)
    $result = $engine.Recognize()
    if ($result -and $result.Text -ieq $Phrase) {
        [Console]::Write($result.Confidence.ToString([Globalization.CultureInfo]::InvariantCulture))
    } else { [Console]::Write('0') }
} finally {
    $engine.Dispose()
    if ($stream) { $stream.Dispose() }
}
