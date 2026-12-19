# Instala o actualiza Explicador Studio. Se corre en PowerShell con:
#
#   irm https://raw.githubusercontent.com/Jomacogo/explicador-studio/main/instalar.ps1 | iex
#
# Qué hace: baja el programa a %LOCALAPPDATA%\ExplicadorStudio, le pone su propio Python (con uv), ffmpeg y un Chromium
# para el montaje, instala Claude Code si no lo tienes y crea dos accesos directos. No pide permisos de administrador,
# no envía nada y nunca toca tus videos. Correrlo otra vez actualiza el programa.
#
# Para instalar en otra unidad, antes del comando:  $env:EXPLICADOR_INSTALAR_EN = 'D:\ExplicadorStudio'
#
# (Este archivo va en UTF-8 sin BOM: con BOM, «irm | iex» falla. Como archivo, PowerShell 5.1 lo lee mal y se relee aquí.)
if ('ñ'.Length -ne 1) {
    $releido = $true
    Invoke-Expression ([IO.File]::ReadAllText($PSCommandPath, [Text.Encoding]::UTF8))
    exit 0
}

& {
    $ErrorActionPreference = 'Stop'
    $ProgressPreference = 'SilentlyContinue'   # la barra de PowerShell 5.1 hace lentísimas las descargas
    $minimoGB = 30
    $zipPublicado = 'https://github.com/Jomacogo/explicador-studio/releases/latest/download/explicador-studio.zip'
    $nombreAtajo = 'Explicador Studio.lnk'
    $repetir = 'Revisa tu conexión y vuelve a correr el comando.'

    function Paso([string]$texto) { Write-Host ''; Write-Host $texto -ForegroundColor Cyan }
    function Aviso([string]$texto) { Write-Host $texto -ForegroundColor Yellow }

    function Mostrar([string]$linea) {
        if ($linea -match '^descarga (\d+)/(\d+) MB (.+)$') {
            Write-Host ("`r  {0}: {1} de {2} MB   " -f $Matches[3], $Matches[1], $Matches[2]) -NoNewline
            if ($Matches[1] -eq $Matches[2]) { Write-Host '' }
        }
        elseif ($linea.Trim()) { Write-Host "  $linea" }
    }

    # Corre un programa y devuelve si salió bien. Lo que escribe en su salida de errores no es un error de PowerShell.
    function Correr([string]$exe, [string[]]$con) {
        $ErrorActionPreference = 'Continue'
        & $exe @con | ForEach-Object { Mostrar "$_" }
        $LASTEXITCODE -eq 0
    }

    # Recién descomprimida, un antivirus puede tener la carpeta tomada unos segundos.
    function Mover([string]$de, [string]$a) {
        for ($i = 0; ; $i++) {
            try { [IO.Directory]::Move($de, $a); return }
            catch { if ($i -ge 20) { throw }; Start-Sleep -Milliseconds 500 }
        }
    }

    function Quitar([string]$ruta) {
        if (Test-Path -LiteralPath $ruta) { Remove-Item -LiteralPath $ruta -Recurse -Force -ErrorAction SilentlyContinue }
    }

    # uv no dice si lo que faltó fue espacio: se mira cuánto queda en el disco elegido y en el del usuario.
    function QueHacer {
        foreach ($d in @([IO.Path]::GetPathRoot($raiz), [IO.Path]::GetPathRoot($env:USERPROFILE)) | Select-Object -Unique) {
            try { $quedan = [math]::Floor((New-Object IO.DriveInfo $d).AvailableFreeSpace / 1GB) } catch { continue }
            if ($quedan -lt 2) { return "Quedan $quedan GB libres en ${d}: libera espacio y vuelve a correr el comando." }
        }
        $repetir
    }

    function CarpetasDeAtajos {
        if ($env:EXPLICADOR_ATAJOS_EN) {
            Join-Path $env:EXPLICADOR_ATAJOS_EN 'Escritorio'
            Join-Path $env:EXPLICADOR_ATAJOS_EN 'Inicio'
        }
        else {
            [Environment]::GetFolderPath('Desktop')
            [Environment]::GetFolderPath('Programs')
        }
    }

    function BuscarUv {
        $c = Get-Command uv -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($c) { return $c.Source }
        $propio = Join-Path $env:USERPROFILE '.local\bin\uv.exe'
        if (Test-Path -LiteralPath $propio) { return $propio }
    }

    # Dónde va: lo que diga la persona, donde ya está instalado (lo sabe su acceso directo) o la carpeta de siempre.
    function Destino($shell) {
        if ($env:EXPLICADOR_INSTALAR_EN) {
            $r = $ExecutionContext.SessionState.Path.GetUnresolvedProviderPathFromPSPath($env:EXPLICADOR_INSTALAR_EN).TrimEnd('\')
            $suya = (Test-Path -LiteralPath "$r\programa\.instalado") -or (Test-Path -LiteralPath "$r\programa.anterior\.instalado")
            # desinstalar borra la carpeta entera: no se mezcla con cosas de la persona, aunque se llame igual. No cuenta lo
            # que deja una instalación de aquí que se cortó.
            $otras = Get-ChildItem -LiteralPath $r -Force -ErrorAction SilentlyContinue | Where-Object { 'programa.nueva', 'temporal', 'cache' -notcontains $_.Name }
            if (-not $suya -and ($r -match '^[A-Za-z]:$' -or $otras)) {
                $r = "$r\ExplicadorStudio"
            }
            return $r
        }
        foreach ($c in CarpetasDeAtajos) {
            if (Test-Path -LiteralPath "$c\$nombreAtajo") {
                $p = $shell.CreateShortcut("$c\$nombreAtajo").WorkingDirectory
                if ($p -and (Test-Path -LiteralPath "$p\.instalado")) { return (Split-Path $p) }
            }
        }
        Join-Path $env:LOCALAPPDATA 'ExplicadorStudio'
    }

    # Baja el programa y sus piezas. Usa las variables de Instalar ($raiz, $programa, $nueva, $anterior, $actualiza).
    function Piezas {
        # --- uv: instala y maneja el Python del programa ---
        $uv = BuscarUv
        if (-not $uv) {
            Paso 'Instalando uv (pone el Python del programa)'
            # en un PowerShell hijo: su instalador exige una política de ejecución que Windows no trae por defecto
            $null = Correr 'powershell' @('-NoProfile', '-ExecutionPolicy', 'Bypass', '-Command', 'irm https://astral.sh/uv/install.ps1 | iex')
            $uv = BuscarUv
            if (-not $uv) { throw "No se pudo instalar uv. $(QueHacer)" }
        }

        # --- el programa ---
        Paso 'Bajando el programa'
        $origen = if ($env:EXPLICADOR_ZIP) { $env:EXPLICADOR_ZIP } else { $zipPublicado }
        $zip = "$raiz\temporal\explicador-studio.zip"
        try {
            if ($origen -match '^https?://') { Invoke-WebRequest -Uri $origen -OutFile $zip -UseBasicParsing }
            else { Copy-Item -LiteralPath $origen -Destination $zip }
            Quitar $nueva
            Add-Type -AssemblyName System.IO.Compression.FileSystem
            [IO.Compression.ZipFile]::ExtractToDirectory($zip, $nueva)
            if (-not (Test-Path -LiteralPath "$nueva\explicador-studio\app\lanzador.py")) { throw 'el zip no trae el programa' }
        }
        catch {
            Quitar $nueva
            throw "No se pudo bajar Explicador Studio ($($_.Exception.GetBaseException().Message)). $(QueHacer)"
        }
        [IO.File]::WriteAllText("$nueva\explicador-studio\.instalado", '')   # con esta marca el programa sabe dónde vive

        # la versión de antes se aparta y solo se borra cuando la nueva ya tiene todas sus piezas
        if (Test-Path -LiteralPath $programa) { Quitar $anterior; Mover $programa $anterior }
        try { Mover "$nueva\explicador-studio" $programa }
        catch {
            if (Test-Path -LiteralPath $anterior) { Mover $anterior $programa }
            throw "No se pudo cambiar el programa por la versión nueva ($($_.Exception.GetBaseException().Message)). Reinicia el PC y vuelve a correr el comando."
        }
        if (Test-Path -LiteralPath "$anterior\.venv") {
            try { Mover "$anterior\.venv" "$programa\.venv" } catch { }   # si no se deja, uv lo arma otra vez
        }
        Quitar $nueva

        Paso 'Instalando las piezas del programa'
        Push-Location -LiteralPath $programa
        try { $completo = Correr $uv @('sync', '--frozen', '--no-dev', '--python-preference', 'only-managed') }
        finally { Pop-Location }
        if (-not $completo) {
            $que = QueHacer
            if (Test-Path -LiteralPath "$anterior\.instalado") {
                try {
                    if (Test-Path -LiteralPath "$programa\.venv") { Mover "$programa\.venv" "$anterior\.venv" }
                    Mover $programa $nueva
                    Mover $anterior $programa
                    Quitar $nueva
                    $que = "Sigue la versión de antes. $que"
                }
                catch { }   # queda la nueva a medias: al repetir el comando se completa
            }
            throw "No se pudieron instalar las piezas del programa. $que"
        }
        Quitar $anterior

        Push-Location -LiteralPath $programa
        try {
            # estas dos también se pueden instalar después desde el programa: si fallan, se avisa y se sigue
            if (-not $env:EXPLICADOR_SIN_MONTAJE) {
                Paso 'Bajando las herramientas del montaje (ffmpeg y Chromium)'
                if (-not (Correr $python @('-m', 'motores.instalar', 'montaje'))) {
                    Aviso 'Las herramientas del montaje quedaron pendientes: instálalas desde el programa, en Componentes.'
                }
            }
            if (-not $env:EXPLICADOR_SIN_CLAUDE) {
                $hay = "import sys; from app import claude; sys.exit(0 if claude.estado(claude.exe_claude(), fresco=True)['instalado'] else 3)"
                if (-not (Correr $python @('-c', $hay))) {
                    Paso 'Instalando Claude Code'
                    if (-not (Correr $python @('-m', 'motores.instalar', 'claude'))) {
                        Aviso 'Claude Code quedó pendiente: instálalo desde el programa, en Componentes.'
                    }
                }
            }
        }
        finally { Pop-Location }
    }

    function Instalar {
        Write-Host 'Explicador Studio' -ForegroundColor Yellow
        Write-Host 'Todo corre en tu PC. Claude usa internet con tu propia cuenta.'

        # --- ¿se puede? ---
        $arq = if ($env:PROCESSOR_ARCHITEW6432) { $env:PROCESSOR_ARCHITEW6432 } else { $env:PROCESSOR_ARCHITECTURE }
        if ($arq -ne 'AMD64' -or [Environment]::OSVersion.Version.Build -lt 17763) {
            throw 'Explicador Studio necesita Windows 10 (versión 1809 o más nueva) o Windows 11, de 64 bits, con procesador Intel o AMD.'
        }
        $shell = New-Object -ComObject WScript.Shell
        $raiz = Destino $shell
        $programa, $nueva, $anterior = "$raiz\programa", "$raiz\programa.nueva", "$raiz\programa.anterior"
        $actualiza = (Test-Path -LiteralPath "$programa\.instalado") -or (Test-Path -LiteralPath "$anterior\.instalado")
        if (-not $actualiza -and (Test-Path -LiteralPath $programa)) {
            throw "La carpeta $programa ya existe y no es de Explicador Studio. Muévela a otro lado y vuelve a correr el comando."
        }
        Write-Host $(if ($actualiza) { "Se actualiza en $raiz" } else { "Se instala en $raiz" })

        $letra = [IO.Path]::GetPathRoot($raiz)
        try { $libres = [math]::Floor((New-Object IO.DriveInfo $letra).AvailableFreeSpace / 1GB) }
        catch { throw "No encuentro la unidad $letra" }
        $hacenFalta = if ($actualiza) { 3 } else { $minimoGB }   # los modelos ya están bajados
        if ($libres -lt $hacenFalta) {
            throw ("Hacen falta $hacenFalta GB libres y hay $libres GB libres en $letra (casi todo son los modelos de dibujo y de voz). " +
                   "Libera espacio o instálalo en otra unidad: escribe  `$env:EXPLICADOR_INSTALAR_EN = 'D:\ExplicadorStudio'  y vuelve a correr el comando.")
        }
        $abierto = Get-Process | Where-Object { $_.Path -and $_.Path.StartsWith("$raiz\", [StringComparison]::OrdinalIgnoreCase) }
        if ($abierto) { throw 'Explicador Studio está abierto. Ciérralo con «Salir» y vuelve a correr el comando.' }

        # Todo en el disco elegido: los temporales, y la caché de uv, que ahí enlaza los archivos en vez de copiarlos.
        $mias = 'TEMP', 'TMP', 'UV_CACHE_DIR'
        $deAntes = @{}
        foreach ($v in $mias) { $deAntes[$v] = [Environment]::GetEnvironmentVariable($v) }
        $python, $pythonw = "$programa\.venv\Scripts\python.exe", "$programa\.venv\Scripts\pythonw.exe"
        try {
            $null = New-Item -ItemType Directory -Force -Path "$raiz\temporal"
            $env:TEMP = $env:TMP = "$raiz\temporal"
            if (-not $env:UV_CACHE_DIR) { $env:UV_CACHE_DIR = "$raiz\cache\uv" }
            Piezas
        }
        finally {
            foreach ($v in $mias) { [Environment]::SetEnvironmentVariable($v, $deAntes[$v]) }
            Quitar "$raiz\temporal"
            if (-not (Test-Path -LiteralPath $programa)) {   # no quedó instalado nada: no se dejan restos
                Quitar "$raiz\cache"
                if (-not (Get-ChildItem -LiteralPath $raiz -Force -ErrorAction SilentlyContinue)) { Quitar $raiz }
            }
        }

        # --- accesos directos: abren pythonw, sin ninguna consola ---
        $atajos = @()
        foreach ($c in CarpetasDeAtajos) {
            try {
                $null = New-Item -ItemType Directory -Force -Path $c
                $l = $shell.CreateShortcut("$c\$nombreAtajo")
                $l.TargetPath, $l.Arguments, $l.WorkingDirectory = $pythonw, '-m app', $programa
                $l.IconLocation, $l.Description = "$programa\app\icono.ico", 'Videos explicativos hechos en tu PC'
                $l.Save()
                $atajos += "$c\$nombreAtajo"
            }
            catch { Aviso "No se pudo crear el acceso directo en $c" }
        }
        [IO.File]::WriteAllText("$raiz\atajos.json", (ConvertTo-Json @{ atajos = @($atajos) }))   # para desinstalar

        Write-Host ''
        Write-Host ("Listo: Explicador Studio quedó {0} en {1}" -f $(if ($actualiza) { 'actualizado' } else { 'instalado' }), $raiz) -ForegroundColor Green
        Write-Host 'Ábrelo con el acceso directo «Explicador Studio» del escritorio o del menú Inicio. Ya puedes cerrar esta ventana.'
        if (-not $actualiza) { Write-Host 'El motor de dibujo y el de voz se instalan desde el programa, en Componentes.' }
        $videos = if ($env:EXPLICADOR_DATOS) { $env:EXPLICADOR_DATOS } else { "$env:USERPROFILE\Videos\Explicador Studio" }
        if ($env:OneDrive -and $videos.StartsWith("$env:OneDrive\", [StringComparison]::OrdinalIgnoreCase)) {
            Aviso "Tus videos quedan en $videos, que OneDrive sube a internet. Si no lo quieres, saca esa carpeta de OneDrive."
        }
        if (-not $env:EXPLICADOR_NO_ABRIR) { Start-Process -FilePath $pythonw -ArgumentList '-m', 'app' -WorkingDirectory $programa }
    }

    # La sesión de la persona queda como estaba: se guardan y se devuelven las variables que estorbarían y la codificación.
    $ajenas = 'UV_PROJECT_ENVIRONMENT', 'UV_PYTHON', 'VIRTUAL_ENV', 'PYTHONHOME', 'PYTHONPATH', 'PLAYWRIGHT_BROWSERS_PATH', 'EXPLICADOR_PROGRAMA', 'PYTHONUTF8'
    $antes = @{}
    foreach ($v in $ajenas) { $antes[$v] = [Environment]::GetEnvironmentVariable($v); [Environment]::SetEnvironmentVariable($v, $null) }
    $env:PYTHONUTF8 = '1'
    $letras = $null
    try { $letras = [Console]::OutputEncoding; [Console]::OutputEncoding = New-Object Text.UTF8Encoding $false } catch { }
    $seguridad = [Net.ServicePointManager]::SecurityProtocol
    $bien = $false
    try {
        [Net.ServicePointManager]::SecurityProtocol = $seguridad -bor [Net.SecurityProtocolType]::Tls12
        Instalar
        $bien = $true
    }
    catch { Write-Host ''; Write-Host $_.Exception.Message -ForegroundColor Red }
    finally {
        [Net.ServicePointManager]::SecurityProtocol = $seguridad
        foreach ($v in $ajenas) { [Environment]::SetEnvironmentVariable($v, $antes[$v]) }
        if ($letras) { try { [Console]::OutputEncoding = $letras } catch { } }
    }
    # solo si se corre como archivo: pegado en la consola, «exit» cerraría la ventana y no se podría leer el mensaje
    if (-not $bien -and ($PSCommandPath -or $releido)) { exit 1 }
}
