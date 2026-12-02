<#
.SYNOPSIS
  Envoie les comptes Active Directory d'un client vers Zapram PSA (SCIM 2.0), en lecture seule sur l'AD.

.DESCRIPTION
  À lancer par Datto RMM (composant « Script PowerShell », planifié toutes les heures) sur un contrôleur de
  domaine ou un poste membre avec le module ActiveDirectory (RSAT). Le script ne modifie jamais l'AD :
  il lit les comptes, puis crée, met à jour ou marque partis les contacts du client dans le PSA.
  Connexion sortante en HTTPS uniquement : aucun port à ouvrir, aucun VPN.

  Variables du composant Datto RMM (ou paramètres) :
    ZapramJeton      jeton du client généré sur sa fiche dans le PSA (variable de type « Sécurisée »).
                     Il n'est jamais écrit dans ce script ni sur le disque.
    ZapramGroupe     facultatif : nom d'un groupe AD ; seuls ses membres (directs et imbriqués) sont envoyés.
    ZapramBaseOU     facultatif : unité d'organisation de départ, ex. OU=Utilisateurs,DC=duval,DC=local.
    ZapramEssai      « 1 » : affiche ce qui serait fait, sans rien envoyer.

  Correspondance : objectGUID → externalId ; sAMAccountName → userName ; mail, givenName, sn, title,
  telephoneNumber, mobile. Un compte désactivé ou absent de l'AD (ou du groupe) est marqué parti dans le PSA.
#>
param(
  [string]$UrlScim = "__URL_SCIM__",
  [string]$Jeton = $env:ZapramJeton,
  [string]$Groupe = $env:ZapramGroupe,
  [string]$BaseOU = $env:ZapramBaseOU,
  [switch]$Essai = ($env:ZapramEssai -eq "1")
)

$ErrorActionPreference = "Stop"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

if (-not $Jeton) { Write-Output "ERREUR : variable ZapramJeton absente."; exit 1 }
if ($UrlScim -notmatch "^https://") { Write-Output "ERREUR : adresse SCIM invalide ($UrlScim)."; exit 1 }
$UrlScim = $UrlScim.TrimEnd("/")
Import-Module ActiveDirectory

$Entetes = @{ Authorization = "Bearer $Jeton"; Accept = "application/scim+json" }

function Appel($Methode, $Chemin, $Corps) {
  $parametres = @{ Method = $Methode; Uri = "$UrlScim$Chemin"; Headers = $Entetes; UseBasicParsing = $true }
  if ($Corps) {
    $parametres.Body = [Text.Encoding]::UTF8.GetBytes(($Corps | ConvertTo-Json -Depth 6))
    $parametres.ContentType = "application/scim+json; charset=utf-8"
  }
  if ($Essai -and $Methode -ne "GET") { Write-Output "[essai] $Methode $Chemin"; return $null }
  return Invoke-RestMethod @parametres
}

# 1. Comptes de l'AD (lecture seule)
$proprietes = "objectGUID","sAMAccountName","mail","userPrincipalName","givenName","sn","displayName","title",
              "telephoneNumber","mobile","Enabled"
$recherche = @{ Filter = "*"; Properties = $proprietes }
if ($BaseOU) { $recherche.SearchBase = $BaseOU }
$comptes = Get-ADUser @recherche | Where-Object { $_.mail -or $_.userPrincipalName }
if ($Groupe) {
  $membres = Get-ADGroupMember -Identity $Groupe -Recursive | Where-Object objectClass -eq "user" |
             ForEach-Object { $_.objectGUID.Guid }
  $comptes = $comptes | Where-Object { $membres -contains $_.objectGUID.Guid }
}
$actifs = @($comptes | Where-Object Enabled)
if ($actifs.Count -eq 0) { Write-Output "ERREUR : aucun compte actif trouvé, rien n'est envoyé (précaution)."; exit 1 }

# 2. Ce que le PSA connaît déjà pour ce client
$connus = @{}
$debut = 1
do {
  $page = Appel GET "/Users?startIndex=$debut&count=200"
  foreach ($r in $page.Resources) { $connus[$r.externalId] = $r }
  $debut += 200
} while ($debut -le $page.totalResults)

function Ressource($c) {
  $tel = @()
  if ($c.telephoneNumber) { $tel += @{ value = $c.telephoneNumber; type = "work" } }
  if ($c.mobile) { $tel += @{ value = $c.mobile; type = "mobile" } }
  $mail = if ($c.mail) { $c.mail } else { $c.userPrincipalName }
  return @{
    schemas = @("urn:ietf:params:scim:schemas:core:2.0:User")
    externalId = $c.objectGUID.Guid; userName = $c.sAMAccountName; active = [bool]$c.Enabled
    name = @{ givenName = "$($c.givenName)"; familyName = "$(if ($c.sn) { $c.sn } else { $c.displayName })" }
    title = "$($c.title)"; emails = @(@{ value = $mail; type = "work"; primary = $true }); phoneNumbers = $tel
  }
}

function Different($r, $c) {
  $mail = if ($c.mail) { $c.mail } else { $c.userPrincipalName }
  return ($r.active -ne [bool]$c.Enabled) -or ($r.name.givenName -ne "$($c.givenName)") -or
         ($c.sn -and $r.name.familyName -ne $c.sn) -or ($c.title -and $r.title -ne $c.title) -or
         ($r.emails[0].value -ne $mail.ToLower()) -or
         ($c.telephoneNumber -and -not ($r.phoneNumbers | Where-Object { $_.value -eq $c.telephoneNumber })) -or
         ($c.mobile -and -not ($r.phoneNumbers | Where-Object { $_.value -eq $c.mobile }))
}

# 3. Arrivées, changements, départs
$crees = 0; $maj = 0; $partis = 0; $erreurs = 0
$vus = @{}
foreach ($c in $comptes) {
  $guid = $c.objectGUID.Guid
  $vus[$guid] = $true
  try {
    $r = $connus[$guid]
    if (-not $r) {
      if ($c.Enabled) { Appel POST "/Users" (Ressource $c) | Out-Null; $crees++ }
    } elseif (Different $r $c) {
      Appel PUT "/Users/$($r.id)" (Ressource $c) | Out-Null
      if ($c.Enabled) { $maj++ } else { $partis++ }
    }
  } catch { $erreurs++; Write-Output "Erreur sur $($c.sAMAccountName) : $($_.Exception.Message)" }
}
foreach ($r in $connus.Values) {
  if ($r.active -and -not $vus[$r.externalId]) {
    try { Appel DELETE "/Users/$($r.id)" | Out-Null; $partis++ }
    catch { $erreurs++; Write-Output "Erreur sur $($r.userName) : $($_.Exception.Message)" }
  }
}

Write-Output "Zapram PSA : $crees créé(s), $maj mis à jour, $partis parti(s), $erreurs erreur(s)."
if ($erreurs) { exit 1 }
