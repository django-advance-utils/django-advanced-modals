[![PyPI version](https://img.shields.io/pypi/v/django-advanced-modals)](https://pypi.org/project/django-advanced-modals/)

# django-advanced-modals

Bootstrap nested modals with AJAX form handling for Django. Modals are class-based views — they handle GET (render the modal) and POST (process buttons/forms) via AJAX, with responses returned as JSON command arrays.

The [django-advance-utils](https://github.com/django-advance-utils) line of Ian Jones's
[django-nested-modals](https://github.com/jonesim/django-modals), forked so that releases can be cut as
the downstream libraries and django-advanced-report-builder need them. The Python package is still
`django_modals`, so existing imports and `INSTALLED_APPS` entries do not change; only the pip name
does. It depends on [ajax-advanced-helpers](https://github.com/django-advance-utils/ajax-advanced-helpers)
and [django-advanced-menus](https://github.com/django-advance-utils/django-advanced-menus).

## Installation

```bash
pip install django-advanced-modals
```

Add to `INSTALLED_APPS`:

```python
INSTALLED_APPS = [
    ...
    'bootstrap_modals',
]
```

Forms render with [django-crispy-forms](https://github.com/django-crispy-forms/django-crispy-forms),
1.x or 2.x. crispy-forms 2 ships its template packs separately, so on 2.x also install
`crispy-bootstrap4` and add it to your settings:

```python
INSTALLED_APPS = [
    ...
    'crispy_forms',
    'crispy_bootstrap4',
]
CRISPY_ALLOWED_TEMPLATE_PACKS = ('bootstrap4',)
CRISPY_TEMPLATE_PACK = 'bootstrap4'
```

On 2.x, `prepended_text`, `appended_text` and field labels are escaped, where 1.x printed them as
HTML. Text there is unaffected, but HTML, such as an icon, has to be marked safe:
`FieldEx('date', appended_text=mark_safe('<i class="fas fa-calendar-alt"></i>'))`. Marked safe, it
renders the same on 1.x; the same goes for `label=`. The date and month pickers' own icons are
marked safe already.

Before 1.0.3 the layout objects in `django_modals.fields` worked on crispy-forms 1.x only, and every
form modal failed on 2.x with `TypeError: FieldEx.render() missing 1 required positional argument:
'context'`.

Add to your base template:

```html
<script src="{% static 'django_modals/js/modals.js' %}"></script>
<link rel="stylesheet" type="text/css" href="{% static 'django_modals/css/modals.css' %}"/>
```

---

## Quick Start

### 1. Define a modal view

```python
# views.py
from django_modals.modals import ModelFormModal

class CompanyModal(ModelFormModal):
    model = Company
    form_fields = ['name', 'active']
    modal_title = ['New Company', 'Edit Company']
```

### 2. Wire up a URL

```python
# urls.py
path('modal/company/<slug:slug>/', CompanyModal.as_view(), name='company_modal'),
```

### 3. Trigger it from a template

```django
{% load modal_tags %}
{% show_modal 'company_modal' 'pk-1' %}          {# edit pk=1 #}
{% show_modal 'company_modal' 'pk-0' %}          {# create new #}
```

---

## Modal Types

### `Modal` — simple content modal

Use for messages, confirmations, or any custom HTML content.

```python
from django_modals.modals import Modal
from django_modals.helper import modal_button

class InfoModal(Modal):
    modal_title = 'Information'

    def modal_content(self):
        return '<p>This action cannot be undone.</p>'

    def get_modal_buttons(self):
        return [modal_button('OK', 'close', 'btn-success')]
```

### `TemplateModal` — modal from a template file

```python
from django_modals.modals import TemplateModal

class HelpModal(TemplateModal):
    modal_title = 'Help'
    modal_template = 'myapp/help_modal.html'

    def modal_context(self):
        return {'section': self.slug.get('section', 'general')}
```

### `FormModal` — non-model form

```python
from django_modals.modals import FormModal

class ContactModal(FormModal):
    form_class = ContactForm
    modal_title = 'Contact Us'

    def form_valid(self, form):
        send_email(form.cleaned_data)
        return self.command_response('reload')
```

### `ModelFormModal` — CRUD modal for a model

The most common modal type. Automatically handles create, edit, view, and delete.

```python
from django_modals.modals import ModelFormModal
from django_modals.processes import PERMISSION_AUTHENTICATED, PERMISSION_STAFF

class PersonModal(ModelFormModal):
    model = Person
    form_fields = ['first_name', 'surname', 'email', 'company']
    modal_title = ['New Person', 'Edit Person', 'View Person']
    permission_create = PERMISSION_AUTHENTICATED
    permission_edit = PERMISSION_AUTHENTICATED
    permission_delete = PERMISSION_STAFF
```

### `MultiFormModal` — multiple independent forms in one modal

```python
from django_modals.modals import MultiFormModal, MultiForm

class NewAccountModal(MultiFormModal):
    modal_title = 'Create Account'
    forms = [
        MultiForm(Company, ['name', 'active']),
        MultiForm(Person, ['first_name', 'surname', 'email']),
    ]

    def forms_valid(self, valid_forms):
        company = valid_forms['CompanyForm'].save()
        person = valid_forms['PersonForm']
        person.instance.company = company
        person.save()
        return self.command_response('reload')
```

---

## URL Slug System

State is passed via a single URL slug encoded as alternating key-value pairs. The slug is parsed into `self.slug` dict inside the modal.

```
pk-1                 →  {'pk': '1'}              edit pk=1
pk-0                 →  {}                       create new
pk-1-modal-view      →  {'pk': '1', ...}         view (read-only)
pk-1-modal-viewedit  →  {'pk': '1', ...}         view with edit button
pk-1-modal-delete    →  {'pk': '1', ...}         delete confirmation
section-help         →  {'section': 'help'}      arbitrary key-value
```

In the URL conf, use `<slug:slug>` for standard slugs or `<str:slug>` when values contain uppercase or special characters.

On an add (no `pk` in the slug), `ModelFormModal` sets each slug value on the new object, so an add url can hand
it its parent: `company_id-5`. A value that would set the primary key is not set: the key's name or attribute name,
the key or link of any model it inherits from, or every part of a composite key at once (one part alone is still
set). Such a value can name an existing row, and setting it made the save update that row rather than add one. Up
to 1.0.9 it was set like any other value.

A key that is one of the form's fields still shows the slug's value, as the field's initial value, and the form
checks that no row has it already. The parts of a composite key the slug names whole are not shown either, as a
form does not check a composite key; one part alone is set, as above.

So a model whose key is a value the caller means to give, such as a `OneToOneField(primary_key=True)`, a natural
key, or a UUID key with no default, and that is not one of the form's fields, no longer gets it from the slug. What
the save does then depends on the key. A UUID key with no default, or an integer key on PostgreSQL, fails for want
of it. On SQLite an integer key is numbered by the database, so a one-to-one key links the new row to whichever row
has that number. A string key is saved as `''`, so every later add updates that row. Set such a key yourself, once
you have checked that no row has it, for example on `form.instance` in `form_valid` before saving. Each value not
set is logged at debug level by `django_modals.modals.form_modals`.

A new object takes every other key in the slug, whatever field it names, including one the form leaves out, which is
saved with the slug's value. To limit that, list the keys an add url is meant to carry in `slug_fields`:

```python
class NoteModal(ModelFormModal):
    model = Note
    form_fields = ['text']
    slug_fields = ('company_id',)
```

A key not listed is not set on the new object, nor shown in the form. It stays in `self.slug` for the modal's own
code, and is logged at debug level. A key that is one of the form's fields is listed like any other, to have the
slug fill it in. Override `get_slug_fields()` to decide per request. With `slug_fields` left as `None`, the default,
a new object takes every key.

A pk given by the url pattern itself, as in `path('note/<int:pk>/', NoteModal.as_view())`, opens the modal as an
edit, as `pk-` in the slug does: titled as an edit, with a Delete button where `permission_delete` allows one, and
checked against `permission_edit`. Up to 1.0.10 such a url opened the modal as an add, titled New, without a Delete
button and checked against `permission_create`, while the save still updated that row.

```python
urlpatterns = [
    path('modal/person/<slug:slug>/', PersonModal.as_view(), name='person_modal'),
]
```

---

## Processes and Permissions

Each modal operation is a *process*. Permissions control who can invoke each process.

### Process constants (`django_modals.processes`)

| Constant | Value | Description |
|---|---|---|
| `PROCESS_CREATE` | 0 | Create new object |
| `PROCESS_EDIT` | 1 | Edit existing object |
| `PROCESS_VIEW` | 2 | Read-only view |
| `PROCESS_DELETE` | 3 | Delete object |
| `PROCESS_EDIT_DELETE` | 4 | Edit with delete button |
| `PROCESS_VIEW_EDIT` | 5 | Read-only with edit button |

### Permission constants

| Constant | Description |
|---|---|
| `PERMISSION_OFF` | No restriction |
| `PERMISSION_DISABLE` | Always disabled |
| `PERMISSION_AUTHENTICATED` | Logged-in users only |
| `PERMISSION_STAFF` | Staff/superusers only |
| `PERMISSION_METHOD` | Delegate to `permission(user, process)` method |

```python
from django_modals.processes import (
    PERMISSION_OFF, PERMISSION_AUTHENTICATED,
    PERMISSION_STAFF, PERMISSION_METHOD
)

class CompanyModal(ModelFormModal):
    model = Company
    form_fields = ['name', 'active']
    permission_create = PERMISSION_AUTHENTICATED
    permission_edit = PERMISSION_AUTHENTICATED
    permission_delete = PERMISSION_STAFF
    permission_view = PERMISSION_OFF

    # Used when permission_X = PERMISSION_METHOD
    @staticmethod
    def permission(user, process):
        return user.groups.filter(name='editors').exists()
```

### What a submitted form may save

A `ModelFormModal`'s process decides whether a submitted form is saved, as well as how the form is drawn. These are
not saved:

- a form submitted to a modal open to view (`PROCESS_VIEW` or `PROCESS_VIEW_EDIT`), whether the url asked for it
  (`modal-view`) or an edit fell back to it because `permission_edit` refused the user;
- a form submitted in edit, edit-delete or delete mode by a user `permission_edit` does not allow (edit-delete is
  granted by `permission_delete`, so it is checked again);
- a form submitted to an add whose object is already saved.

Each is answered with `modal_permission_denied()` and logged at warning level, and `form_valid` is not called.
Buttons, select2 searches and ajax calls are answered as before in every mode, and the view-edit modal's edit button
(`button_make_edit`) opens the edit form only for a user who could save it, with a Delete button only where
`permission_delete` allows one (up to 1.0.10 it always drew one, which deleted nothing where `permission_delete`
refused it). Override `refuse_form_post()` to refuse a submitted form on other grounds. Up to 1.0.10 a form
submitted in view mode was saved, though the browser drew it read-only.

### The project's permission check

Before any of the above, `BaseModalMixin.dispatch` can ask the project. Name a function in
`settings.DJANGO_ADVANCED_PERMISSION_CHECK`:

```python
DJANGO_ADVANCED_PERMISSION_CHECK = 'myproject.permissions.check'

def check(request, kind, name, obj=None):  # kind 'modal', name modal_permission_name(), obj the modal
    return True
```

It is asked when the modal opens, when it is submitted and for every button posted to it, and
through `view_permission` (django-advanced-menus' hook on a link's target) for every menu item that
opens it, which is hidden when refused. The name
is the modal's `permission_name` if it has one, else the url name it was reached by (what a menu
item opening it is called), else its dotted class path when it is drawn from inside another view. A
refused modal shows a "Permission denied" message (`modal_permission_denied`, which a modal can
override) instead of opening. A bare `Modal` -- the message boxes `message()` and `confirm()` draw,
and the refusal itself -- is never asked; set `check_permission = False` to exempt another. With the
setting unset every modal opens. ajax-advanced-helpers and
django-advanced-datatables read the same setting, each with a `kind` of its own.

---

## ModelFormModal Reference

### Class attributes

| Attribute | Type | Description |
|---|---|---|
| `model` | Model class | Required |
| `form_fields` | list | Field names to include |
| `form_class` | Form class | Override auto-generated form |
| `modal_title` | str or list | Single title, or `[create, edit, view]` |
| `size` | `'sm'` / `'md'` / `'lg'` | Modal dialog size (default `'lg'`) |
| `labels` | dict | Field label overrides |
| `help_texts` | dict | Field help text overrides |
| `widgets` | dict | Widget overrides |
| `field_classes` | dict | Form field class overrides |
| `error_messages` | dict | Error message overrides |
| `permission_create` | constant | Create permission |
| `permission_edit` | constant | Edit permission |
| `permission_view` | constant | View permission |
| `permission_delete` | constant | Delete permission |
| `slug_fields` | tuple or `None` | The slug keys a new object takes (default `None`: every key) |
| `delete_message` | str | Confirmation message for delete |
| `delete_title` | str | Title for delete confirmation |
| `focus` | bool | Auto-focus first field (default `True`) |
| `lazy` | bool | Load modal content via AJAX (default `False`) |

### Hook methods

```python
class PersonModal(ModelFormModal):
    model = Person
    form_fields = ['first_name', 'surname', 'company']

    @staticmethod
    def form_setup(form, **kwargs):
        """Customise form fields before rendering — runs on GET and invalid POST."""
        form.fields['company'].queryset = Company.objects.filter(active=True)

    def form_valid(self, form):
        """Override save logic. Must return a command response."""
        instance = form.save()
        return self.command_response('reload')

    def post_save(self, created, form):
        """Runs after save, before the response is built."""
        if created:
            notify_team(form.instance)

    def object_delete(self):
        """Runs after the object is deleted."""
        audit_log(self.object)
```

---

## MultiFormModal Reference

Forms are defined with `MultiForm` instances. Each `MultiForm` accepts the same field-configuration arguments as `ModelFormModal`.

```python
MultiForm(
    model,
    fields,
    form_id=None,        # Defaults to '<ModelName>Form'
    labels={},
    help_texts={},
    widgets={},
    field_classes={},
    error_messages={},
)
```

Override methods on the modal:

```python
class AccountModal(MultiFormModal):
    forms = [
        MultiForm(Company, ['name']),
        MultiForm(Person, ['first_name', 'surname']),
    ]

    def form_setup(self, form, **kwargs):
        """Called for each form individually. Return a layout or None."""
        if form.form_id == 'PersonForm':
            form.fields['surname'].required = True
        return None

    def get_instances(self, form_id):
        """Return a model instance for edit mode."""
        if form_id == 'CompanyForm':
            return Company.objects.get(pk=self.slug.get('pk'))

    def forms_valid(self, valid_forms):
        company = valid_forms['CompanyForm'].save()
        person = valid_forms['PersonForm']
        person.instance.company = company
        person.save()
        return self.command_response('reload')
```

---

## Forms

### `ModelCrispyForm`

The default base form used by `ModelFormModal`. Inherits from `ModelForm` and applies crispy-forms layout automatically. Use it directly when you need a custom `form_class`:

```python
from django_modals.forms import ModelCrispyForm

class PersonForm(ModelCrispyForm):
    class Meta:
        model = Person
        fields = ['first_name', 'surname', 'email']

class PersonModal(ModelFormModal):
    form_class = PersonForm
```

### `CrispyForm`

For non-model forms with crispy rendering:

```python
from django_modals.forms import CrispyForm
from django import forms

class SearchForm(CrispyForm):
    query = forms.CharField()
    active_only = forms.BooleanField(required=False)
```

### Advanced field configuration with `FieldEx`

Pass a tuple `(field_name, options_dict)` in `form_fields` for per-field configuration:

```python
from django_modals.helper import FieldEx

class CompanyModal(ModelFormModal):
    model = Company
    form_fields = [
        'name',
        ('status', {'label': 'Current Status', 'help_text': 'Active or inactive'}),
        FieldEx('notes', template='custom_field.html'),
    ]
```

---

## Widgets

```python
from django_modals.widgets.select2 import Select2, Select2Multiple, select2_ajax_result
from django_modals.widgets.colour_picker import ColourPickerWidget
from django_modals.widgets.datepicker import JQueryDatepickerWidget
from django_modals.widgets.month_picker import MonthPickerWidget
```

### Select2

```python
class CompanyModal(ModelFormModal):
    model = Company
    form_fields = ['name', 'tags', 'owner']
    widgets = {
        'tags': Select2Multiple,
        'owner': Select2,
    }
```

**AJAX-powered Select2** — give the widget `attrs={'ajax': True}` and define a `select2_<fieldname>` method on the
modal to answer each search:

```python
def select2_owner(self, search=None, **kwargs):
    qs = Person.objects.filter(name__icontains=search or '')
    return select2_ajax_result([(p.pk, str(p)) for p in qs])
```

**Items are text.** An item's `text` is drawn as text, whether it comes from a search, from the widget's
`select_data` or from the chosen option. An item drawn with markup has it in a key of its own, `html`, beside the
plain `text` that is searched and shown as a tooltip. `html` is drawn as it is, so build it with `format_html`:

```python
def person_item(person):
    return {
        'id': person.pk,
        'text': f'{person.name}, {person.company}',
        'html': format_html('<b>{}</b>, {}', person.name, person.company),
    }

widget.select_data = [person_item(person)]                       # items given with the page
return select2_ajax_result([person_item(p) for p in qs])         # items from a search
```

A placeholder is text too, unless it is marked safe: `'placeholder': mark_safe('<i class="fas fa-search"></i> Search')`.
A widget with an `html_template` or `html_result_template` of its own draws its items with that instead: build the
element with `$('<span>').text(item.text)` rather than joining the text into a string of markup.

### TinyMCE

`django_modals.widgets.widgets.TinyMCE` is a textarea drawn as a TinyMCE editor. Include the editor
with `{% lib_include 'TinyMce' module='django_modals.includes' %}`.

**Licence.** The package bundles **TinyMCE 8.11.1**, which is licensed under the **GNU General Public
License, version 2 or later**, not under this package's MIT licence (`django_modals/static/django_modals/tinymce/license.md`;
the third-party notices are beside it in `notices.txt`, and a copy of the licence is `LICENSE-TinyMCE.md`). The bundled files are the minified build from the
`tinymce` package on npm, unchanged; their source is at https://github.com/tinymce/tinymce (tag `8.11.1`).
The include also loads `tinymce_defaults.js`, which sets `license_key: 'gpl'` for every editor on the page,
agreeing to TinyMCE's open-source licence terms; TinyMCE 7 and later disable an editor that has no key.
Serving the editor to a browser distributes it, so a project using this widget takes on the GPL's terms for
TinyMCE, or needs a commercial licence from Tiny. A commercial key goes in the editor's own init settings,
and also needs Tiny's `licensekeymanager` plugin, which is not bundled: give it through `external_plugins`,
or the editor is disabled.

**Defaults.** `tinymce_defaults.js` also turns off the upgrade prompt and the "Build with TinyMCE" link,
wraps toolbar buttons that do not fit onto another row (`toolbar_mode: 'wrap'`), and stamps the files
TinyMCE loads for itself with its version (`cache_suffix`). An editor's own init settings override any of
them. A project that sets defaults of its own with `tinymce.overrideDefaults` must spread
`...tinymce.defaultOptions` into them, or it replaces these. It also stops a Bootstrap 4 modal taking focus
back from TinyMCE's menus, colour picker and dialogs, which are drawn outside the modal.

**Upgrading from 1.x.** Until 2.0.0 the package bundled TinyMCE 4.9.11 (LGPL-2.1). Settings written for 4
need changing for 8; Tiny's migration guides cover each step
(https://www.tiny.cloud/docs/tinymce/latest/migration-from-4x/,
https://www.tiny.cloud/docs/tinymce/latest/migration-from-5x/,
https://www.tiny.cloud/docs/tinymce/latest/migration-from-6x/,
https://www.tiny.cloud/docs/tinymce/latest/migration-from-7x/). The ones most likely to matter:

- Plugins that became part of the editor (`textcolor`, `colorpicker`, `contextmenu`, `paste`, `hr`, `print`,
  `noneditable`, `tabfocus`, `textpattern`, `imagetools`, `spellchecker`, `toc`, `template`, `bbcode`,
  `fullpage`, `legacyoutput`) are gone or paid; listing one in `plugins` makes the editor log an error.
- `theme: 'modern'` and `skin: 'lightgray'` are gone (the theme is `silver`, the skin `oxide` or
  `oxide-dark`), and so is the jQuery plugin (`jquery.tinymce`).
- The toolbar's `styleselect`, `fontselect` and `fontsizeselect` became `styles`, `fontfamily` and
  `fontsize`.
- A custom button is registered with `editor.ui.registry.addButton` (`onAction`, not `onclick`) and a menu
  with `addMenuButton`; the toolbar is drawn once, at init, so a button cannot be added afterwards.
- Two settings change behaviour without an error: `readonly: 1` is ignored (use `readonly: true`), and
  `forced_root_block: ''` was removed in 6, so text is always kept in paragraphs.
- `editor.setMode(...)` is `editor.mode.set(...)`, `tinymce.editors` is `tinymce.get()`, and the editor's
  classes are `.tox-*` rather than `.mce-*`.
- `height` is now the whole editor's, toolbar and status bar included, rather than the text area's.

Run `collectstatic --clear` (or remove the old `django_modals/tinymce/` from the static root) after
upgrading: several of 4's files sat at the paths 8 uses.

---

## Template Tags

```django
{% load modal_tags %}

{# Link that opens a modal #}
{% show_modal 'url_name' 'pk-1' %}
{% show_modal 'url_name' 'pk-1' css_class='btn btn-primary' label='Edit' %}

{# AJAX button that calls a method on the current modal #}
{% modal_button_method 'Save Draft' 'save_draft' %}

{# Delete button #}
{% modal_delete 'url_name' slug='pk-1' text='Delete' %}
```

---

## AJAX Commands

Modal button handlers and `form_valid` must return a command response. Commands are processed client-side by `ajax_helpers.process_commands`.

```python
# Close the modal and reload the page
return self.command_response('reload')

# Close the modal only
return self.command_response('close')

# Redirect
return self.command_response('redirect', url='/dashboard/')

# Update a DOM element without closing the modal
self.add_command('html', selector='#status', html='<span>Saved</span>')
return self.command_response()

# Replace the modal content
return self.command_response('overwrite_modal', html=rendered_html)
```

A `close` holds the commands after it in the same response until the modal has gone, so they act on
the modal underneath: `post_modal`, and anything else that ends in `send_inputs`, posts to whichever
modal is on top. A close that arrives while the modal is still opening, which Bootstrap would ignore,
takes effect once it has opened. If the page refuses the hide by preventing `hide.bs.modal`, the
modal stays and the commands after the close run at once.

Custom button handlers are methods named `button_<name>`:

```python
class ReportModal(TemplateModal):
    modal_title = 'Report'
    modal_template = 'report.html'

    def button_export(self, **kwargs):
        data = generate_csv(self.slug.get('pk'))
        return self.command_response('save_file', filename='report.csv', data=data)
```

---

## Lazy Loading

Set `lazy = True` on a modal to defer content loading until the modal is opened. Useful for slow queries:

```python
class HeavyReportModal(TemplateModal):
    lazy = True
    modal_title = 'Report'
    modal_template = 'report.html'
```

---

## JSON Field Mixin

`JsonFieldMixin` expands a `JSONField` into individually editable typed form fields:

```python
from django_modals.modals import ModelFormModal, JsonFieldMixin
from django import forms

class CompanyModal(JsonFieldMixin, ModelFormModal):
    model = Company
    form_fields = ['name']
    json_field = 'extra'
    json_field_config = {
        'notes': (forms.CharField, {'required': False, 'label': 'Notes'}),
        'priority': (forms.ChoiceField, {
            'choices': [('low', 'Low'), ('high', 'High')],
            'required': False,
        }),
    }
```

The modal renders an "Add field" dropdown; selecting a key adds that field to the form. On save, all values are packed back into the JSON column.

---

## Development / Example Project

```bash
docker-compose up
```

Django app runs at `http://localhost:8007`. See `django_examples/modal_examples/views/` for working examples of every modal type.

```bash
# Run tests
cd django_examples
python manage.py test django_modals
```
