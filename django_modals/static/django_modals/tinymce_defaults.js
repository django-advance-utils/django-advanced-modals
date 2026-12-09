// What every TinyMCE editor on the page starts from. An editor's own init settings override any of these.
tinymce.overrideDefaults({
    ...tinymce.defaultOptions,
    // TinyMCE 7 and later run under the GPL with this key, and are disabled with a warning without one.
    license_key: 'gpl',
    promotion: false,
    // TinyMCE loads its theme, model, icons, plugins and skin itself, by urls of its own that carry no
    // version. Static files are cached for a long time, so without this a browser can hand an editor the
    // previous release's plugin files.
    cache_suffix: '?v=' + tinymce.majorVersion + '.' + tinymce.minorVersion
});
