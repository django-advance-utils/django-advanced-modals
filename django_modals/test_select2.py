"""What a Select2 widget writes to the page: its options, the items given as ``select_data``, and its placeholder.

    django-admin test django_modals.test_select2 --settings=django_modals.test_settings --pythonpath=.

A page is read back as a browser reads it, by ``html.parser``, so each test asks what arrived rather than how it was
written.
"""

import json
import re
import shutil
import subprocess
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock, skipUnless

from django import forms
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from django_modals.modals import ModelFormModal
from django_modals.test_settings import INSTALLED_APPS
from django_modals.widgets.select2 import ModelSelect2ChoiceField, Select2, Select2Multiple, select2_ajax_result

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
        self.tags, self.scripts, self.groups, self.options = [], [], [], []
        self.select = {}
        self._open = None
        self.feed(markup)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        self._open = tag
        if tag == 'select':
            self.select = dict(attrs)
        elif tag == 'optgroup':
            self.groups.append(dict(attrs)['label'])
        elif tag == 'option':
            self.options.append({**dict(attrs), 'text': ''})

    def handle_endtag(self, tag):
        self._open = None

    def handle_data(self, data):
        if self._open == 'script':
            self.scripts.append(data)
        elif self._open == 'option':
            self.options[-1]['text'] += data


def rendered(widget, value=None, **attrs):
    return str(widget.render('pick', value, {'id': 'id_pick', **attrs}))


class Noted:
    """Gives each option an attribute, as a widget's ``create_option`` may."""

    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        option['attrs'].update({'data-note': str(label), 'data-off': False})
        return option


class NotedSelect2(Noted, Select2):
    pass


class NotedSelect2Multiple(Noted, Select2Multiple):
    pass


@override_settings(INSTALLED_APPS=[*INSTALLED_APPS, 'django_modals'])
class AnOptionReadsBackAsItWasGiven(SimpleTestCase):
    """Every value, label, group name and attribute is escaped, unless it is marked safe."""

    WIDGETS = (NotedSelect2, NotedSelect2Multiple)

    def test_a_plain_and_a_grouped_option(self):
        for widget in self.WIDGETS:
            for name in NAMES:
                with self.subTest(widget=widget.__name__, name=name):
                    page = Page(rendered(widget(choices=[(name, name), (name, [(f'{name} 2', name)])])))

                    self.assertEqual(['select', 'option', 'optgroup', 'option', 'script'], page.tags)
                    self.assertEqual([name], page.groups)
                    self.assertEqual(
                        [
                            {'value': name, 'data-note': name, 'text': name},
                            {'value': f'{name} 2', 'data-note': name, 'text': name},
                        ],
                        page.options,
                    )

    def test_the_chosen_option_is_still_chosen(self):
        for widget, value in ((NotedSelect2, '3/4" "wide"'), (NotedSelect2Multiple, ['3/4" "wide"'])):
            with self.subTest(widget=widget.__name__):
                page = Page(rendered(widget(choices=[('1', 'One'), ('3/4" "wide"', 'Three')]), value=value))

                self.assertEqual([False, True], ['selected' in option for option in page.options])

    def test_a_label_marked_safe_is_markup(self):
        label = format_html('Oak <small>{}</small>', '<20 mm>')

        self.assertIn(
            '<option value="1">Oak <small>&lt;20 mm&gt;</small></option>', rendered(Select2(choices=[('1', label)]))
        )

    def test_a_model_choice_is_escaped_once(self):
        person = User(pk=1, username='Salt & <pepper>')
        with mock.patch.object(User.objects, 'get', return_value=person):
            form = type('PickForm', (forms.Form,), {'pick': ModelSelect2ChoiceField(model=User)})(initial={'pick': 1})
            page = Page(str(form['pick']))

        self.assertEqual(['Salt & <pepper>'], [option['text'] for option in page.options])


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


class PersonField(forms.ChoiceField):
    """A field that answers its searches with people."""

    model = User


class NamedPersonField(PersonField):
    """One that names them itself, and draws them with markup."""

    @staticmethod
    def select_str(person):
        return f'{person.first_name} ({person.username})'

    @staticmethod
    def select_html(person):
        return format_html('<b>{}</b> ({})', person.first_name, person.username)


class ASearchSendsMarkupAsHtml(TestCase):
    """What a search answers with: ``text``, and ``html`` beside it only where markup was asked for."""

    @classmethod
    def setUpTestData(cls):
        cls.people = [User.objects.create(username=f'u{n}', first_name=f'<i>{n}</i>') for n in range(3)]

    def search(self, field_class, **kwargs):
        class PickModal(ModelFormModal):
            model = User
            field_classes = {'username': field_class()}

            def select2_username(self, **search):
                return self.select2_ajax_search(filter_field='username', filter_search='startswith', **search)

        return json.loads(PickModal().select2_username(**kwargs).content)

    def test_a_field_with_no_names_of_its_own(self):
        self.assertEqual(
            {'results': [{'id': str(p.id), 'text': str(p)} for p in self.people], 'pagination': {'more': False}},
            self.search(PersonField, search='u'),
        )

    def test_a_field_with_a_name_and_markup(self):
        person = self.people[1]

        self.assertEqual(
            [{'id': str(person.id), 'text': '<i>1</i> (u1)', 'html': '<b>&lt;i&gt;1&lt;/i&gt;</b> (u1)'}],
            self.search(NamedPersonField, search='u1')['results'],
        )

    def test_a_page_of_results_says_there_are_more(self):
        found = self.search(NamedPersonField, page_len=2, page=1)

        self.assertEqual((2, {'more': True}), (len(found['results']), found['pagination']))

    def test_the_helper_takes_pairs_and_whole_items(self):
        item = {'id': 2, 'text': 'Oak, 20 mm', 'html': format_html('<b>{}</b>, 20 mm', 'Oak')}

        self.assertEqual(
            {'results': [{'id': 1, 'text': '<b>Ash</b>'}, item]},
            json.loads(select2_ajax_result([(1, '<b>Ash</b>'), item]).content),
        )


@override_settings(INSTALLED_APPS=[*INSTALLED_APPS, 'django_modals'])
class APlaceholderIsTextUnlessMarkedSafe(SimpleTestCase):

    PLACEHOLDER = re.compile(r'\bdata,\n\s*(.*),\n')

    def placeholder(self, widget=Select2, **attrs):
        script = ''.join(Page(rendered(widget(attrs=attrs))).scripts)
        return json.loads(self.PLACEHOLDER.search(script).group(1))

    def test_text_comes_back_as_typed(self):
        for widget in (Select2, Select2Multiple):
            for name in NAMES:
                with self.subTest(widget=widget.__name__, name=name):
                    self.assertEqual(name, self.placeholder(widget, placeholder=name))

    def test_markup_stays_markup_with_its_text_beside_it(self):
        icon = mark_safe("<i class='fas fa-search'></i> Find &amp; pick")

        self.assertEqual({'id': '', 'text': 'Find & pick', 'html': icon}, self.placeholder(placeholder=icon))

    def test_markup_stays_out_of_the_select_tag(self):
        # Django writes an attribute marked safe as it is, so a quote in it would end the attribute, and lose the id.
        icon = mark_safe('<i class="fas fa-search"></i> Find &amp; "pick"')

        for widget in (Select2, Select2Multiple):
            with self.subTest(widget=widget.__name__):
                page = Page(rendered(widget(attrs={'placeholder': icon})))

                self.assertEqual(['select', 'script'], page.tags)
                self.assertEqual(('id_pick', 'Find & "pick"'), (page.select.get('id'), page.select.get('placeholder')))
                self.assertEqual(icon, self.placeholder(widget, placeholder=icon)['html'])

    def test_text_in_the_select_tag_is_as_typed(self):
        for name in NAMES:
            with self.subTest(name=name):
                select = Page(rendered(Select2(attrs={'placeholder': name}))).select
                self.assertEqual(('id_pick', name), (select.get('id'), select.get('placeholder')))

    def test_without_one_it_is_a_dash(self):
        self.assertEqual('-', self.placeholder())
        self.assertEqual('-', self.placeholder(placeholder=''))


@skipUnless(shutil.which('node'), 'needs Node to run widget_select2.js')
class TheScriptDrawsTextAsText(SimpleTestCase):
    """``widget_select2.js`` itself, run in Node with a stand-in for jQuery that records how each element was filled."""

    SCRIPT = Path(__file__).parent / 'static' / 'django_modals' / 'js' / 'widget_select2.js'
    HARNESS = """
        const vm = require('vm');
        const {source, items, ajax, data} = JSON.parse(require('fs').readFileSync(0, 'utf8'));
        let given;
        class Element {
            constructor(markup) { this.markup = markup; this.length = 1; }
            text(value) { this.text_ = value; return this; }
            html(value) { this.html_ = value; return this; }
            select2(params) { given = params; return this; }
        }
        for (const name of ['attr', 'closest', 'hover', 'keydown', 'next', 'on', 'removeAttr'])
            Element.prototype[name] = function () { return this; };
        global.document = {body: {}};
        global.$ = global.jQuery = made => made instanceof Element ? made : new Element(made);
        global.django_modal = {active_modal_container_id: () => 'modal-0', modal_div: () => $('<div>')};
        vm.runInThisContext(source);
        select2_widget.initselect2('id_pick', ajax, {enabled: false}, data === null ? undefined : data, '-');
        const drawn = element => ({markup: element.markup, text: element.text_, html: element.html_});
        console.log(JSON.stringify(items.map(item => ['templateSelection', 'templateResult'].map(
            template => given[template] ? drawn(given[template](item)) : null))));
    """

    def drawn(self, items, ajax=False, data=None):
        """How each item is drawn, chosen and in the list."""
        given = {'source': self.SCRIPT.read_text(encoding='utf-8'), 'items': items, 'ajax': ajax, 'data': data}
        run = subprocess.run(
            ['node', '-e', self.HARNESS], input=json.dumps(given), capture_output=True, encoding='utf-8', timeout=30
        )
        self.assertEqual('', run.stderr)
        return json.loads(run.stdout)

    def test_a_name_is_drawn_as_text(self):
        for kwargs in ({'ajax': True}, {'data': []}):
            with self.subTest(**kwargs):
                as_text = [[{'markup': '<span>', 'text': name}] * 2 for name in NAMES]

                self.assertEqual(as_text, self.drawn([{'id': '1', 'text': name} for name in NAMES], **kwargs))

    def test_html_is_drawn_as_markup(self):
        item = {'id': '1', 'text': 'Oak, 20 mm', 'html': '<b>Oak</b>, 20 mm'}

        self.assertEqual([[{'markup': '<span>', 'html': item['html']}] * 2], self.drawn([item], ajax=True))

    def test_no_html_is_drawn_as_text(self):
        item = {'id': '1', 'text': 'Oak', 'html': None}

        self.assertEqual([[{'markup': '<span>', 'text': 'Oak'}] * 2], self.drawn([item], ajax=True))

    def test_a_select_of_plain_options_is_left_to_select2(self):
        self.assertEqual([[None, None]], self.drawn([{'id': '1', 'text': 'Oak'}]))
