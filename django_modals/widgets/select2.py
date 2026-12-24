import json
from html import unescape
from django.forms import Select, ChoiceField, TypedChoiceField, SelectMultiple, MultipleChoiceField
from django.core.exceptions import ValidationError
from django.http import JsonResponse
from django.utils.html import conditional_escape, escape, strip_tags
from django.utils.safestring import SafeData, mark_safe


# What could end a script element, or start a comment in one, written as javascript escapes, which read back the same.
SCRIPT_SAFE = str.maketrans({'<': r'\u003c', '>': r'\u003e', '&': r'\u0026'})


def script_json(data):
    """``data`` as JSON to write into a ``<script>`` as the value it is: ``var data = {{ data }};``.

    JSON is javascript, so it needs no quotes round it and no ``JSON.parse``, and nothing in one of its strings can
    end the string or the script. Marked safe because it is for a script, where an HTML entity is not decoded.
    """
    return mark_safe(json.dumps(data).translate(SCRIPT_SAFE))


def widget_attrs(widget):
    """An option's attributes, as Django's own select writes them: True bare, False left out, the rest quoted."""
    return ''.join([f' {n}' if v is True else f' {n}="{conditional_escape(v)}"'
                    for n, v in widget['attrs'].items() if v is not False])


def select2_ajax_result(results):
    """The answer to a search. Each result is ``(id, text)``, or a dict of the item Select2 is to have.

    The text is drawn as text. An item drawn with markup has it as ``html``, which is drawn as it is, so build that
    with ``format_html``: ``{'id': 1, 'text': 'Oak, 20 mm', 'html': format_html('<b>{}</b>, 20 mm', 'Oak')}``.
    """
    return JsonResponse({'results': [r if isinstance(r, dict) else {'id': r[0], 'text': r[1]} for r in results]})


def placeholder_text(placeholder):
    """The words of a placeholder marked safe, without its markup."""
    return unescape(strip_tags(placeholder)).strip()


def script_placeholder(placeholder):
    """A placeholder as the widget's script hands it to Select2: text as text, and one marked safe as markup."""
    if isinstance(placeholder, SafeData):
        # `text` as well, for a select that draws no markup of its own, and for a multiple select's search box.
        return script_json({'id': '', 'text': placeholder_text(placeholder), 'html': placeholder})
    return script_json(str(placeholder or '-'))


class SelectGroupMixin:
    """Writes the options, faster than Django's template does for a long list, and escaped as it escapes them: every
    value, label, group name and attribute, unless it is marked safe."""

    def get_context(self, name, value, attrs):
        # noinspection PyUnresolvedReferences
        context = super().get_context(name, value, attrs)
        options = []
        for group_name, group_choices, group_index in context['widget']['optgroups']:
            if group_name:
                options.append(f'<optgroup label="{conditional_escape(group_name)}">')
            for option in group_choices:
                options.append(f'<option value="{conditional_escape(option["value"])}"{widget_attrs(option)}>'
                               f'{conditional_escape(option["label"])}</option>')
            if group_name:
                options.append('</optgroup>')
        context['options_str'] = mark_safe(''.join(options))
        attrs = context['widget']['attrs']
        context['widget']['script_placeholder'] = script_placeholder(attrs.get('placeholder'))
        if isinstance(attrs.get('placeholder'), SafeData):
            # The select's tag has every attribute too, one marked safe as it is, where a quote in it ends it.
            attrs['placeholder'] = placeholder_text(attrs['placeholder'])
        return context


def add_width(style):
    no_space_style = style.replace(' ', '')
    if not style:
        return 'width:100%'
    elif not no_space_style.startswith('width:') and ';width:' not in no_space_style:
        return style + ';width:100%'
    return style


class ClearableMixin:
    """Tell the template whether this select may be cleared.

    Select2's clear control is a cross on the widget, titled "Remove all items" -- its own wording,
    written for a multiple select. On a REQUIRED single select it offers something that cannot be
    done: clearing empties the field, the form will not validate, and the only way out is to pick a
    value again. It was on unconditionally.

    `is_required` is set on every widget by `Field.__init__`, so this is the field's own answer
    rather than a guess. It is NOT the same as the `required` attribute in the html: `Select`
    renders that only where the first option is empty, so a required field with a default -- which
    has no blank option -- carries no `required` attribute at all, and reading the attribute back
    would say "optional" for exactly the fields that most need the cross gone.

    It is a snapshot, though: `Field.__init__` copies `required` onto the widget once, where
    Django's own `required` attribute is read from `field.required` at render time. A form that
    flips `self.fields[x].required` after construction is not reflected here, so a field made
    optional at runtime keeps the cross off, and one made required keeps it on.
    """

    def get_context(self, name, value, attrs):
        # noinspection PyUnresolvedReferences
        context = super().get_context(name, value, attrs)
        context['widget']['allow_clear'] = not self.is_required
        return context


class Select2(ClearableMixin, SelectGroupMixin, Select):
    template_name = 'django_modals/widgets/select2.html'

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context['widget']['attrs']['style'] = add_width(context['widget']['attrs'].get('style', ''))
        if hasattr(self, 'select_data'):
            context['widget']['select_data'] = script_json(self.select_data)
        return context


class TypedSelect2(SelectGroupMixin, TypedChoiceField):
    template_name = 'django_modals/widgets/select2.html'


class Select2Multiple(ClearableMixin, SelectGroupMixin, SelectMultiple):
    template_name = 'django_modals/widgets/select2.html'
    new_marker = 'new:'

    def __init__(self, *args, **kwargs):
        tags = kwargs.pop('tags', False)
        if tags:
            kwargs.setdefault('attrs', {}).update({'new_marker': self.new_marker, 'tags': True})
        super().__init__(*args, **kwargs)

    def get_context(self, name, value, attrs):
        context = super().get_context(name, value, attrs)
        context['widget']['attrs']['style'] = add_width(context['widget']['attrs'].get('style', ''))
        return context


class ModelSelect2ChoiceField(ChoiceField):

    def validate(self, value):
        if self.required and not value:
            raise ValidationError(self.error_messages['required'], code='required')
        return value

    def to_python(self, value):
        if value:
            return self.model.objects.get(pk=value)

    def __init__(self, *args, **kwargs):
        self.model = kwargs.pop('model')
        if 'widget' not in kwargs:
            kwargs['widget'] = Select2(attrs={'ajax': True})
        super().__init__(*args, **kwargs)

    def prepare_value(self, value):
        if value:
            model_object = self.model.objects.get(pk=value)
            self.choices = ((model_object.id, escape(str(model_object))),)
        return super().prepare_value(value)


class MultipleChoiceFieldAddValues(MultipleChoiceField):

    widget = Select2Multiple

    def valid_value(self, value):
        return True

    def clean(self, value):
        return_data = {'existing': [], 'new': []}
        for v in value:
            if v.startswith(Select2Multiple.new_marker):
                return_data['new'].append(v[len(Select2Multiple.new_marker):])
            else:
                return_data['existing'].append(v)
        return return_data

    def widget_attrs(self, widget):
        return {'new_marker': Select2Multiple.new_marker, 'tags': True}


class ChoiceFieldAddValues(ChoiceField):

    new_marker = 'new:'

    def __init__(self, choices=None, model=None, display_field=None, widget=None, **kwargs):
        if model and display_field:
            choices = model.objects.values_list('id', display_field)
        if not widget:
            self.widget = Select2(attrs={'new_marker': 'new:', 'tags': True})
        super().__init__(choices=choices, **kwargs)

    def clean(self, value):
        return value

    def bound_data(self, data, initial):
        if data and self.new_data(data):
            if self.choices[-1][1] != self.new_data(data):
                self.choices.append((data, self.new_data(data)))
        return super().bound_data(data, initial)

    @classmethod
    def new_data(cls, value):
        if value.startswith(cls.new_marker):
            return value[len(cls.new_marker):]
