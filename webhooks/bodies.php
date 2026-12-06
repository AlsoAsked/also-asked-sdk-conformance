<?php

// Webhook vector bodies, encoded the way the server encodes them: json_encode() with its default flags, so slashes
// are escaped as \/ and non-ASCII characters as \uXXXX (plan section 2.15). tools/vectors.py runs this file and
// signs the bytes with openssl. Prints a JSON object of body name to base64 bytes.
//
// Synthetic values only: example.com addresses, made-up IDs, no real keys.

declare(strict_types=1);

function result(string $question, array $position, array $children = [], bool $ai = false): array
{
    return [
        'question' => $question,
        'position' => $position,
        'answer_excerpt' => 'Synthetic answer excerpt for ' . strtolower($question),
        'answer_href' => 'https://example.com/answers/' . implode('-', $position),
        'answer_page_title' => 'Example answers',
        'ai_overview' => $ai,
        'ai_overview_hrefs' => $ai ? ['https://example.org/source'] : null,
        'ai_overview_page_titles' => $ai ? ['Example source'] : null,
        'results' => $children,
    ];
}

function search(array $overrides = []): array
{
    $term = 'café au lait';
    return array_merge([
        'id' => 'ConfSearch000000000000000000000A',
        'language' => 'en',
        'region' => 'us',
        'latitude' => null,
        'longitude' => null,
        'status' => 'success',
        'deleted' => false,
        'depth' => 2,
        'cached' => false,
        'created_at' => '2026-12-01T12:00:00+00:00',
        'updated_at' => '2026-12-01T12:00:09+00:00',
        'cached_at' => null,
        'queries' => [[
            'term' => $term,
            'status' => 'success',
            'language_fallback' => false,
            'region_fallback' => false,
            'results' => [
                result("What is {$term}?", [1], [result("Is {$term} sweet?", [1, 1]), result("How is {$term} made?", [1, 2], [], true)]),
                result("Why drink {$term}?", [2]),
            ],
        ]],
    ], $overrides);
}

function event(string $type, string $environment, array $search): array
{
    return ['event_id' => 'ConfEvent0000000000000000000000A', 'event_type' => $type, 'environment' => $environment] + $search;
}

$deleted = search([
    'language' => null, 'region' => null, 'status' => null, 'deleted' => true, 'depth' => null, 'cached' => null,
    'updated_at' => '2026-12-01T12:30:00+00:00', 'queries' => null,
]);

$v1 = search();
unset($v1['queries']);
$v1['queries'] = 'not a list of queries';

$bodies = [
    'v1.1-success' => json_encode(event('search_succeeded', 'live', search())),
    'v1.1-sandbox' => json_encode(event('search_succeeded', 'sandbox', search())),
    'v1.1-deleted' => json_encode(event('search_succeeded', 'live', $deleted)),
    'v1.1-queries-null' => json_encode(event('search_started', 'live', search(['status' => 'running', 'queries' => null]))),
    'v1.1-unescaped-utf8' => json_encode(event('search_succeeded', 'live', search()), JSON_UNESCAPED_UNICODE | JSON_UNESCAPED_SLASHES),
    'v1.1-trailing-newline' => json_encode(event('search_succeeded', 'live', search())) . "\n",
    'non-object' => json_encode([1, 2, 3]),
    'empty' => '',
    'v1-unnormalisable' => json_encode($v1),
];

$out = [];
foreach ($bodies as $name => $bytes) {
    if ($bytes === false) {
        fwrite(STDERR, "json_encode failed for {$name}\n");
        exit(1);
    }
    $out[$name] = base64_encode($bytes);
}
echo json_encode($out, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES), "\n";
