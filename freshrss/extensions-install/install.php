<?php
/*
 * Run by the freshrss Deployment's install-extensions initContainer, i.e. while no FreshRSS is running
 * (strategy Recreate), so nothing else is writing the user's config.php.
 *
 * 1. Puts the pinned release of the Article Full Text extension (Af_Readability) in the extensions
 *    volume. No download if that version is already there. To upgrade: change VERSION and SHA256.
 * 2. Once only, switches it on for USER and FEEDS. "Once" = the user has no FEEDS_KEY attribute yet, so
 *    later changes in the FreshRSS settings pages are never overwritten. To change the feeds, use
 *    those pages, not this file.
 * 3. Once only, replaces the first choice of feeds (PREVIOUS_FEEDS) with FEEDS, if it is still in place.
 *    "Once" = the backup it takes first (BEFORE_FEEDS_CHANGE) does not exist yet.
 *
 * Any failure exits non-zero: the pod stays in Init and the usual pod alerts fire.
 */
declare(strict_types=1);

const VERSION = '0.9.1';
const SHA256 = 'fcc97e87e3e19634cacbad7b906a6ab2b40ac672fd7e992011fdc14bfc84554c';
const URL = 'https://github.com/Niehztog/freshrss-af-readability/releases/download/' . VERSION
	. '/xExtension-Af_Readability.zip';
const FOLDER = 'xExtension-Af_Readability';
const EXTENSIONS = '/var/www/FreshRSS/extensions';

const USER = 'ennui2342';
const CONFIG = '/var/www/FreshRSS/data/users/' . USER . '/config.php';
const FEEDS_KEY = 'ext_af_readability_feeds';
// Chosen for rsscast (tm ce31539d): 112 Anthropic Engineering Blog, 111 Anthropic News,
// 38 Asking the Wrong Questions, 3 Silicon Valley Product Group.
const FEEDS = [3 => true, 38 => true, 111 => true, 112 => true];
// The first choice, 2026-12-30 (tm 58e36cd8): 20 Clarkesworld, 113 Lightspeed, 114 Uncanny.
const PREVIOUS_FEEDS = [20 => true, 113 => true, 114 => true];
const BEFORE_FEEDS_CHANGE = CONFIG . '.before-feeds-ce31539d.php';

set_error_handler(static function (int $no, string $message, string $file, int $line): bool {
	if (!(error_reporting() & $no)) {
		return false;
	}
	throw new ErrorException($message, 0, $no, $file, $line);
});

function installedVersion(string $folder): ?string {
	$file = $folder . '/metadata.json';
	return is_file($file) ? (json_decode((string)file_get_contents($file), true)['version'] ?? null) : null;
}

function removeTree(string $path): void {
	if (is_link($path) || is_file($path)) {
		unlink($path);
	} elseif (is_dir($path)) {
		foreach (array_diff(scandir($path), ['.', '..']) as $name) {
			removeTree($path . '/' . $name);
		}
		rmdir($path);
	}
}

/** The files are read by Apache (www-data) and owned by root. */
function makeReadable(string $path): void {
	chmod($path, is_dir($path) ? 0755 : 0644);
	if (is_dir($path)) {
		foreach (array_diff(scandir($path), ['.', '..']) as $name) {
			makeReadable($path . '/' . $name);
		}
	}
}

function download(): string {
	$curl = curl_init(URL);
	curl_setopt_array($curl, [
		CURLOPT_RETURNTRANSFER => true,
		CURLOPT_FOLLOWLOCATION => true,
		CURLOPT_FAILONERROR => true,
		CURLOPT_CONNECTTIMEOUT => 15,
		CURLOPT_TIMEOUT => 120,
	]);
	$body = curl_exec($curl);
	if (!is_string($body)) {
		throw new RuntimeException('download failed: ' . curl_error($curl));
	}
	if (!hash_equals(SHA256, hash('sha256', $body))) {
		throw new RuntimeException('checksum mismatch: ' . hash('sha256', $body));
	}
	return $body;
}

function installExtension(): void {
	$target = EXTENSIONS . '/' . FOLDER;
	if (installedVersion($target) === VERSION) {
		echo FOLDER . ' ' . VERSION . " already installed\n";
		return;
	}

	$zipFile = tempnam(sys_get_temp_dir(), 'ext');
	file_put_contents($zipFile, download());

	// FreshRSS loads every folder holding a metadata.json, so unpack one level down and move it in.
	$staging = EXTENSIONS . '/.install';
	removeTree($staging);
	mkdir($staging);
	$zip = new ZipArchive();
	if ($zip->open($zipFile) !== true || !$zip->extractTo($staging)) {
		throw new RuntimeException('cannot unpack the archive');
	}
	$zip->close();
	unlink($zipFile);
	if (installedVersion($staging . '/' . FOLDER) !== VERSION) {
		throw new RuntimeException('the archive does not hold ' . FOLDER . ' ' . VERSION);
	}
	makeReadable($staging . '/' . FOLDER);

	removeTree($target);
	rename($staging . '/' . FOLDER, $target);
	removeTree($staging);
	echo FOLDER . ' ' . VERSION . " installed\n";
}

/** Whether this config still has the first choice of feeds. */
function hasPreviousFeeds(array $config): bool {
	return json_decode((string)($config[FEEDS_KEY] ?? ''), true) == PREVIOUS_FEEDS;
}

/** FreshRSS keeps its own config.php.bak.php, but overwrites it on every save. */
function backUpConfig(string $backup): void {
	copy(CONFIG, $backup);
	chmod($backup, 0660);
	chgrp($backup, 'www-data');
}

/** Same format and same replace-by-rename as Minz_Configuration::save(). */
function saveConfig(array $config): void {
	$tmp = CONFIG . '.tmp.php';
	file_put_contents($tmp, "<?php\nreturn " . var_export($config, true) . ';', LOCK_EX);
	if ((include $tmp) !== $config) {
		throw new RuntimeException('the new config does not read back');
	}
	chown($tmp, fileowner(CONFIG));
	chgrp($tmp, filegroup(CONFIG));
	chmod($tmp, fileperms(CONFIG) & 0777);
	rename($tmp, CONFIG);
}

/**
 * When config.php is briefly missing (about monthly here), FreshRSS silently restores it from
 * config.php.bak.php. A copy from before the switch-on would turn the extension off again,
 * and one from before the change of feeds would bring the first choice back.
 */
function refreshRestoreCopy(array $config): void {
	$copy = CONFIG . '.bak.php';
	$restored = is_file($copy) ? include $copy : null;
	if (is_array($restored) && isset($restored[FEEDS_KEY])
		&& (!hasPreviousFeeds($restored) || hasPreviousFeeds($config))) {
		return;
	}
	copy(CONFIG, $copy);
	if ((include $copy) !== $config) {
		throw new RuntimeException($copy . ' does not read back');
	}
	echo "restore copy brought up to date\n";
}

function switchOn(): void {
	if (!is_file(CONFIG)) {
		echo 'user ' . USER . " does not exist yet, nothing to switch on (restart the pod once it does)\n";
		return;
	}
	$config = include CONFIG;
	if (!is_array($config)) {
		throw new RuntimeException(CONFIG . ' does not return an array');
	}
	if (hasPreviousFeeds($config) && !is_file(BEFORE_FEEDS_CHANGE)) {
		backUpConfig(BEFORE_FEEDS_CHANGE);
		$config[FEEDS_KEY] = json_encode(FEEDS, JSON_THROW_ON_ERROR);
		saveConfig($config);
		refreshRestoreCopy($config);
		echo 'feeds changed to ' . implode(', ', array_keys(FEEDS)) . "\n";
		return;
	}
	if (isset($config[FEEDS_KEY])) {
		echo "already set up once, user settings left alone\n";
		refreshRestoreCopy($config);
		return;
	}

	backUpConfig(CONFIG . '.before-af-readability.php');

	$config['extensions_enabled']['Af_Readability'] = true;
	$config[FEEDS_KEY] = json_encode(FEEDS, JSON_THROW_ON_ERROR);

	saveConfig($config);
	refreshRestoreCopy($config);
	echo 'switched on for ' . USER . ', feeds ' . implode(', ', array_keys(FEEDS)) . "\n";
}

try {
	installExtension();
	switchOn();
} catch (Throwable $t) {
	fwrite(STDERR, 'install-extensions: ' . $t->getMessage() . "\n");
	exit(1);
}
