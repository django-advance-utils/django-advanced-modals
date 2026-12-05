"""The layout objects in ``django_modals.fields`` render under crispy-forms 1.x and 2.x.

crispy-forms 2 dropped ``form_style`` from a layout object's ``render()``, so it calls
``render(form, context, template_pack=...)`` where 1.x called
``render(form, form_style, context, template_pack=...)``. Written for 1.x, every form modal
raised ``TypeError: FieldEx.render() missing 1 required positional argument: 'context'``.
These run under whichever crispy-forms is installed; run them under both.
"""

from unittest import skipIf

import django
from crispy_forms.layout import Layout
from crispy_forms.utils import render_crispy_form
from django import forms
from django.contrib.auth.models import AnonymousUser, User
from django.db import models
from django.forms import modelform_factory
from django.test import RequestFactory, SimpleTestCase
from django.test.utils import isolate_apps
from django.utils.safestring import mark_safe

from django_modals.fields import FieldEx, FieldNoLabel, Flex, Label, MultiFieldRow
from django_modals.form_helpers import RegularHelper
from django_modals.modals import ModelFormModal
from django_modals.widgets.jquery_datepicker import DatePicker
from django_modals.widgets.month_picker import MonthPicker


class _Form(forms.Form):
    name = forms.CharField(label='Name')
    price = forms.CharField(label='Price')
    code = forms.CharField(label='Code')
    note = forms.CharField(label='Note')

    def __init__(self, *layout, **kwargs):
        super().__init__(**kwargs)
        # Read by the layout objects, as CrispyFormMixin sets it.
        self.mode = []
        self.helper = RegularHelper(self)
        self.helper.form_tag = False
        self.helper.layout = Layout(*layout)


def rendered(*layout):
    return render_crispy_form(_Form(*layout))


class EachLayoutObjectRenders(SimpleTestCase):

    def test_field_ex(self):
        html = rendered(FieldEx('name'))

        self.assertIn('name="name"', html)
        self.assertIn('Name', html)

    def test_field_ex_with_prepended_and_appended_text(self):
        html = rendered(FieldEx('price', prepended_text='£', appended_text='.00'))

        self.assertIn('name="price"', html)
        self.assertIn('£', html)
        self.assertIn('.00', html)

    def test_flex(self):
        html = rendered(Flex(FieldEx('name'), FieldEx('code')))

        self.assertIn('d-flex', html)
        self.assertIn('name="name"', html)
        self.assertIn('name="code"', html)

    def test_flex_puts_the_form_mode_back(self):
        form = _Form(Flex(FieldEx('name')))
        render_crispy_form(form)

        self.assertEqual([], form.mode)

    def test_multi_field_row(self):
        html = rendered(MultiFieldRow('Both', 'name', 'code'))

        self.assertIn('Both', html)
        self.assertIn('name="name"', html)
        self.assertIn('name="code"', html)

    def test_multi_field_row_puts_the_form_mode_back(self):
        form = _Form(MultiFieldRow('Both', 'name', 'code'))
        render_crispy_form(form)

        self.assertEqual([], form.mode)

    def test_label(self):
        html = rendered(Label('note', 'Free text'))

        self.assertIn('>Note</div>', html)
        self.assertIn('>Free text</div>', html)

    def test_field_no_label(self):
        html = rendered(FieldNoLabel('note'))

        self.assertIn('name="note"', html)
        self.assertIn('d-none', html)


class PrependedAndAppendedTextIsEscapedUnlessMarkedSafe(SimpleTestCase):
    """crispy-forms 1.x printed it with ``|safe``; crispy-bootstrap4 escapes it.

    So HTML in ``prepended_text``/``appended_text`` has to be marked safe to render on 2.x, and
    marked safe it renders the same on both.
    """

    ICON = '<i class="fas fa-calendar-alt fa-fw"></i>'

    def test_marked_safe_it_is_markup(self):
        self.assertIn(self.ICON, rendered(FieldEx('price', appended_text=mark_safe(self.ICON))))

    def test_the_picker_widgets_icons_are_markup(self):
        for widget in (DatePicker, MonthPicker):
            with self.subTest(widget=widget.__name__):
                html = rendered(FieldEx('price', appended_text=widget.crispy_kwargs['appended_text']))

                self.assertIn(self.ICON, html)


class ANewObjectTakesNoKeyFromTheSlug(SimpleTestCase):
    """A modal opened without a ``pk`` makes a new object and sets each slug value on it. A value for its primary
    key would make the save update that row rather than add one, so no key is taken from the slug."""

    @staticmethod
    def modal_for(model, **slug):
        modal = ModelFormModal()
        modal.model = model
        modal.slug = slug
        modal.kwargs = {}
        modal.request = RequestFactory().get('/')
        modal.request.user = AnonymousUser()
        modal.process_slug_kwargs()
        return modal

    @classmethod
    def made_from(cls, model, **slug):
        return cls.modal_for(model, **slug).object

    def test_the_models_key_is_not_taken(self):
        user = self.made_from(User, id='7', username='someone')

        self.assertIsNone(user.pk)
        self.assertEqual('someone', user.username)

    def test_pk_is_not_taken_either(self):
        # A slug naming ``pk`` opens the edit branch, so no request reaches here with one. The guard is for a
        # subclass that changes how the branch is chosen.
        user = self.made_from(User, pk='7', username='someone')

        self.assertIsNone(user.pk)

    @isolate_apps('django_modals')
    def test_a_foreign_key_is_still_taken(self):
        class Parent(models.Model):
            class Meta:
                app_label = 'django_modals'

        class Note(models.Model):
            parent = models.ForeignKey(Parent, on_delete=models.CASCADE)

            class Meta:
                app_label = 'django_modals'

        self.assertEqual('5', self.made_from(Note, parent_id='5').parent_id)

    @isolate_apps('django_modals')
    def test_no_key_of_a_multi_table_child_or_of_its_parents_is_taken(self):
        class Parent(models.Model):
            name = models.CharField(max_length=20)

            class Meta:
                app_label = 'django_modals'

        class Child(Parent):
            size = models.IntegerField(null=True)

            class Meta:
                app_label = 'django_modals'

        class GrandChild(Child):
            colour = models.CharField(max_length=20)

            class Meta:
                app_label = 'django_modals'

        keys = {'id': '7', 'parent_ptr_id': '7', 'child_ptr_id': '7'}
        for key, value in keys.items():
            with self.subTest(key=key):
                grand_child = self.made_from(GrandChild, **{key: value, 'name': 'one', 'colour': 'red'})

                self.assertEqual(
                    {'id': None, 'parent_ptr_id': None, 'child_ptr_id': None},
                    {name: getattr(grand_child, name) for name in keys},
                )
                self.assertEqual(('one', 'red'), (grand_child.name, grand_child.colour))

    @isolate_apps('django_modals')
    def test_no_link_to_a_parent_is_taken_when_it_is_not_the_key(self):
        class Parent(models.Model):
            name = models.CharField(max_length=20)

            class Meta:
                app_label = 'django_modals'

        class OwnKeyChild(Parent):
            own = models.AutoField(primary_key=True)

            class Meta:
                app_label = 'django_modals'

        class Other(models.Model):
            other_id = models.AutoField(primary_key=True)

            class Meta:
                app_label = 'django_modals'

        class TwoParents(Parent, Other):
            class Meta:
                app_label = 'django_modals'

        for model, key in ((OwnKeyChild, 'parent_ptr_id'), (TwoParents, 'other_ptr_id')):
            with self.subTest(model=model.__name__, key=key):
                made = self.made_from(model, **{key: '7', 'name': 'one'})

                self.assertIsNone(getattr(made, key))
                self.assertEqual('one', made.name)

    @skipIf(django.VERSION < (5, 2), 'composite primary keys are new in Django 5.2')
    @isolate_apps('django_modals')
    def test_a_whole_composite_key_is_not_taken_and_a_part_still_is(self):
        class OrderLine(models.Model):
            pk = models.CompositePrimaryKey('order_no', 'line_no')
            order_no = models.IntegerField()
            line_no = models.IntegerField()
            text = models.CharField(max_length=20)

            class Meta:
                app_label = 'django_modals'

        modal = self.modal_for(OrderLine, order_no='7', line_no='1', text='x')
        line = modal.object

        self.assertEqual((None, None, 'x'), (line.order_no, line.line_no, line.text))
        # Nor are the parts shown in the form, which does not check a composite key: posted back, they would update
        # the row.
        self.assertFalse({'order_no', 'line_no'} & set(modal.initial))

        line = self.made_from(OrderLine, order_no='7', text='x')

        self.assertEqual(('7', None, 'x'), (line.order_no, line.line_no, line.text))

    @skipIf(django.VERSION < (5, 2), 'composite primary keys are new in Django 5.2')
    @isolate_apps('django_modals')
    def test_a_composite_key_of_foreign_keys_named_by_attname(self):
        class Order(models.Model):
            class Meta:
                app_label = 'django_modals'

        class Product(models.Model):
            class Meta:
                app_label = 'django_modals'

        class OrderProduct(models.Model):
            pk = models.CompositePrimaryKey('order_id', 'product_id')
            order = models.ForeignKey(Order, on_delete=models.CASCADE)
            product = models.ForeignKey(Product, on_delete=models.CASCADE)

            class Meta:
                app_label = 'django_modals'

        modal = self.modal_for(OrderProduct, order_id='7', product_id='1')

        self.assertEqual((None, None), (modal.object.order_id, modal.object.product_id))
        self.assertFalse({'order', 'order_id', 'product', 'product_id'} & set(modal.initial))

        made = self.made_from(OrderProduct, order_id='7')

        self.assertEqual(('7', None), (made.order_id, made.product_id))

    @isolate_apps('django_modals')
    def test_a_key_that_is_a_form_field_still_shows_the_slugs_value(self):
        class Owner(models.Model):
            class Meta:
                app_label = 'django_modals'

        class Coded(models.Model):
            code = models.CharField(max_length=10, primary_key=True)
            name = models.CharField(max_length=20)

            class Meta:
                app_label = 'django_modals'

        class Profile(models.Model):
            owner = models.OneToOneField(Owner, on_delete=models.CASCADE, primary_key=True)
            name = models.CharField(max_length=20)

            class Meta:
                app_label = 'django_modals'

        for model, key, field in ((Coded, 'code', 'code'), (Profile, 'owner_id', 'owner')):
            with self.subTest(model=model.__name__, key=key):
                modal = self.modal_for(model, **{key: 'K10', 'name': 'one'})
                form = modelform_factory(model, fields=[field, 'name'])(instance=modal.object, initial=modal.initial)

                self.assertNotEqual('K10', getattr(modal.object, model._meta.pk.attname))
                self.assertEqual(('K10', 'one'), (form[field].value(), form['name'].value()))
