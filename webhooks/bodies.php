<?php

// Encodes the webhook vector bodies the way the server encodes them: json_encode() with its default flags, so
// slashes are escaped as \/ and non-ASCII characters as \uXXXX (contract). tools/vectors.py resolves each
// body from scenarios/fixtures.json and passes them on stdin as a JSON object of body name to
// {"json": value, "flags": "default" | "unescaped", "prefix": string, "suffix": string} or {"raw": string}; this
// prints a JSON object of body name to the base64 of the bytes. Objects are decoded as objects, so {} stays {}.

declare(strict_types=1);

$input = json_decode((string) file_get_contents('php://stdin'), false, 512, JSON_THROW_ON_ERROR);

$out = [];
foreach (get_object_vars($input) as $name => $body) {
    if (property_exists($body, 'raw')) {
        $bytes = $body->raw;
    } else {
        $flags = $body->flags === 'unescaped' ? JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES : 0;
        $bytes = $body->prefix . json_encode($body->json, $flags | JSON_THROW_ON_ERROR) . $body->suffix;
    }
    $out[$name] = base64_encode($bytes);
}
echo json_encode($out, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES), "\n";
