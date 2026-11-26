param(
    [Parameter(Mandatory = $true, Position = 0)]
    [string]$Message
)

$ErrorActionPreference = "Stop"

$staged = git diff --cached --name-only
if (-not $staged) {
    Write-Error "Tidak ada file yang di-stage. Jalankan 'git add <file>' terlebih dahulu."
    exit 1
}

$counts = @{
    chatbot  = 0
    data     = 0
    ontology = 0
    frontend = 0
    backend  = 0
}

foreach ($file in $staged) {
    $norm = $file -replace "\\", "/"
    if (
        $norm -eq "backend/app/services/graphrag_service.py" -or
        $norm -eq "backend/app/routers/chat.py" -or
        $norm -eq "backend/tests/test_chat.py" -or
        $norm -eq "frontend/src/components/ChatDrawer.tsx"
    ) {
        $counts.chatbot++
    }
    elseif ($norm -like "data/*") {
        $counts.data++
    }
    elseif ($norm -like "ontology/*") {
        $counts.ontology++
    }
    elseif ($norm -like "frontend/*") {
        $counts.frontend++
    }
    else {
        $counts.backend++
    }
}

$authors = @{
    chatbot  = "Yosua Valentino <184183907+yopalll@users.noreply.github.com>"
    data     = "bayu <229546430+byuubub@users.noreply.github.com>"
    ontology = "vshndrr <234542813+vshndrr@users.noreply.github.com>"
    frontend = "Albariqi Deanda Tarigan <234525503+albariqitarigan@users.noreply.github.com>"
    backend  = "NAS <90076897+DemonAITYX@users.noreply.github.com>"
}

$contributorAuthors = @{
    bayu     = $authors.data
    byuubub  = $authors.data
    vshndrr  = $authors.ontology
    albariqi = $authors.frontend
    yopal    = $authors.chatbot
    yosua    = $authors.chatbot
    yopalll  = $authors.chatbot
    nabil    = $authors.backend
    nas      = $authors.backend
    demon    = $authors.backend
}

$contribFiles = @($staged | Where-Object { ($_ -replace "\\", "/") -match "^data/contributions/([a-z0-9-]+)_.*\.jsonl$" })
if ($contribFiles.Count -gt 0 -and $contribFiles.Count -eq @($staged).Count) {
    $firstNorm = ($contribFiles[0] -replace "\\", "/")
    if ($firstNorm -match "^data/contributions/([a-z0-9]+)[_-].*\.jsonl$") {
        $handle = $Matches[1].ToLower()
        if ($contributorAuthors.ContainsKey($handle)) {
            $selectedAuthor = $contributorAuthors[$handle]
            Write-Host "Kontribusi data terdeteksi ($handle)"
            Write-Host "Author otomatis  : $selectedAuthor"
            git commit --author="$selectedAuthor" -m "$Message"
            exit $LASTEXITCODE
        }
    }
    Write-Host "Kontribusi data terdeteksi: memakai git user lokal masing-masing."
    git commit -m "$Message"
    exit $LASTEXITCODE
}

$topModule = ($counts.GetEnumerator() | Sort-Object Value -Descending | Select-Object -First 1).Name
$selectedAuthor = $authors[$topModule]

Write-Host "Modul terdeteksi : $topModule"
Write-Host "Author otomatis  : $selectedAuthor"

git commit --author="$selectedAuthor" -m "$Message"
