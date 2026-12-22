"""What a Select2 widget writes to the page: its options, the items given as ``select_data``, and its placeholder.

    django-admin test django_modals.test_select2 --settings=django_modals.test_settings --pythonpath=.

A page is read back as a browser reads it, by ``html.parser``, so each test asks what arrived rather than how it was
written.
"""

import json
import re
from html.parser import HTMLParser

from django.test import SimpleTestCase, override_settings
from django.utils.html import format_html

from django_modals.test_settings import INSTALLED_APPS
from django_modals.widgets.select2 import Select2

#: Names people type, and names that would be more than text if they were written to the page as they are.
NAMES = [
    'Plain name',
    'Salt & pepper',
    '50% done',
    '100%20grey',
    'The "big" one',
    "The other's",
    'A `quoted` name',
    r'C:\temp\new',
    '${1 + 1}',
    'a < b > c',
    '<b>bold</b>',
    '&amp; written out',
    '</script><i>after</i>',
    '<!--<script>',
    'Ünïcode \u2028 name',
]


class Page(HTMLParser):
    """The elements and scripts in some markup, as a browser's parser finds them."""

    def __init__(self, markup):
        super().__init__()
        self.tags, self.scripts = [], []
        self._open = None
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self._open = tag

    def handle_endtag(self, tag):
        self._open = None

    def handle_data(self, data):
        if self._open == 'script':
            self.scripts.append(data)


def rendered(widget, value=None, **attrs):
    return str(widget.render('pick', value, {'id': 'id_pick', **attrs}))


@override_settings(INSTALLED_APPS=[*INSTALLED_APPS, 'django_modals'])
class SelectDataReachesTheScriptAsItWasGiven(SimpleTestCase):
    """``select_data`` is written into the widget's script as the value it is, and handed straight to Select2."""

    DATA = re.compile(r'^\s*var data(?: = (?P<data>.*))?;\n\s*select2_widget\.initselect2\(', re.MULTILINE)

    def data_in(self, markup):
        page = Page(markup)
        self.assertEqual(['select', 'script'], page.tags)
        found = self.DATA.search(''.join(page.scripts))
        self.assertIsNotNone(found, 'the data does not go straight to initselect2')
        # html.parser does not know that `<!--<script>` keeps a script open past its `</script>`, so ask outright.
        self.assertNotRegex(found['data'] or '', '[<>&]')
        return None if found['data'] is None else json.loads(found['data'])

    def test_every_name_comes_back_as_typed(self):
        for name in NAMES:
            with self.subTest(name=name):
                widget = Select2()
                widget.select_data = [{'id': 1, 'text': name}]

                self.assertEqual([{'id': 1, 'text': name}], self.data_in(rendered(widget)))

    def test_markup_and_groups_come_back_as_given(self):
        widget = Select2()
        widget.select_data = [
            {'text': 'Group', 'children': [{'id': 1, 'text': 'a > b', 'html': format_html('<b>{}</b>', 'a > b')}]},
            {'id': 2, 'text': 'Two', 'selected': True},
        ]

        self.assertEqual(widget.select_data, self.data_in(rendered(widget)))

    def test_without_select_data_there_is_none(self):
        self.assertIsNone(self.data_in(rendered(Select2())))

    def test_an_empty_list_is_still_a_list(self):
        widget = Select2()
        widget.select_data = []

        self.assertEqual([], self.data_in(rendered(widget)))
