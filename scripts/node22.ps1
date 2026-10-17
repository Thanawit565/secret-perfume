# Use Node 22 for THIS PowerShell session only (system PATH untouched). Astro 7 needs Node >= 22.22.
# Usage:  . .\scripts\node22.ps1   then run npm / npx as usual.
# Keep this file ASCII-only: Windows PowerShell 5.1 reads BOM-less UTF-8 as ANSI and Thai text breaks parsing.
$node22 = 'C:\Users\DELL\tools\node-v22.23.3'
if (-not (Test-Path "$node22\node.exe")) { throw "Node 22 not found at $node22 - see CLAUDE.md (Node section)" }
$env:Path = "$node22;" + $env:Path
Write-Host "node $(node --version) / npm $(npm --version)"
