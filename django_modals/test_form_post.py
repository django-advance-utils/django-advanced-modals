"""What a ``ModelFormModal`` does with a submitted form, and which slug keys a new object takes.

A form is posted as the browser posts it: to the modal's url, over ajax, with the form's fields. The modal over
``auth.User`` is only for a table the test database has; its fields stand for any model's.
"""

import re
from unittest import mock

from django.contrib.auth.models import AnonymousUser, User
from django.db import models
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from django.test.utils import isolate_apps
from django.urls import path

from django_modals.modals import ModelFormModal
from django_modals.processes import (
    PERMISSION_DISABLE,
    PERMISSION_METHOD,
    PERMISSION_OFF,
    PROCESS_EDIT,
    PROCESS_EDIT_DELETE,
    PROCESS_VIEW,
)
from django_modals.test_settings import INSTALLED_APPS

LOGGER = 'django_modals.modals.form_modals'


class NameModal(ModelFormModal):
    model = User
    form_fields = ['username', 'first_name']

    def modal_permission_denied(self):
        return HttpResponse('refused')

    def button_ping(self, **_kwargs):
        return self.command_response('pong')


class NoEditModal(NameModal):
    permission_edit = PERMISSION_DISABLE


class DeleteNotEditModal(NameModal):
    permission_delete = PERMISSION_OFF
    permission_edit = PERMISSION_DISABLE


class DeleteAndEditModal(NameModal):
    permission_delete = PERMISSION_OFF


class ByMethodModal(NameModal):
    permission_delete = PERMISSION_METHOD
    permission_edit = PERMISSION_METHOD
    allowed = (PROCESS_EDIT_DELETE, PROCESS_EDIT)

    def permission(self, user, process):
        return process in self.allowed


class OnlyViewModal(NameModal):
    """Chooses view itself, as a modal does for a row it shows but will not change."""

    def get_process(self, user, process):
        return True, PROCESS_VIEW


class AddOverARowModal(NameModal):
    """Opened to add, but given a row that is already saved."""

    def process_slug_kwargs(self):
        has_perm = super().process_slug_kwargs()
        self.object = User.objects.get(username='one')
        return has_perm


class ListedModal(NameModal):
    form_fields = ['username']
    slug_fields = ('last_name',)


class EveryKeyModal(NameModal):
    form_fields = ['username']


urlpatterns = [
    path('name/<str:slug>/', NameModal.as_view(), name='name'),
    path('name-by-pk/<int:pk>/', NameModal.as_view(), name='name_by_pk'),
    path('no-edit/<str:slug>/', NoEditModal.as_view(), name='no_edit'),
    path('no-edit-by-pk/<int:pk>/', NoEditModal.as_view(), name='no_edit_by_pk'),
    path('delete-not-edit/<str:slug>/', DeleteNotEditModal.as_view(), name='delete_not_edit'),
    path('delete-and-edit/<str:slug>/', DeleteAndEditModal.as_view(), name='delete_and_edit'),
    path('delete-and-edit-by-pk/<int:pk>/', DeleteAndEditModal.as_view(), name='delete_and_edit_by_pk'),
    path('by-method/<str:slug>/', ByMethodModal.as_view(), name='by_method'),
    path('only-view/<str:slug>/', OnlyViewModal.as_view(), name='only_view'),
    path('add-over-a-row/<str:slug>/', AddOverARowModal.as_view(), name='add_over_a_row'),
    path('listed/<str:slug>/', ListedModal.as_view(), name='listed'),
    path('every-key/<str:slug>/', EveryKeyModal.as_view(), name='every_key'),
]


def anonymous_user(get_response):
    """The user a modal is asked about; the test settings have no session or auth middleware."""

    def middleware(request):
        request.user = AnonymousUser()
        return get_response(request)

    return middleware


@override_settings(
    ROOT_URLCONF='django_modals.test_form_post', MIDDLEWARE=['django_modals.test_form_post.anonymous_user']
)
class ModalPostTestBase(TestCase):

    def setUp(self):
        self.user = User.objects.create(username='one', first_name='Before')

    def post(self, url, **data):
        return self.client.post(url, data, HTTP_X_REQUESTED_WITH='XMLHttpRequest')

    def post_name(self, url):
        return self.post(url, username='one', first_name='After')

    def assertSaved(self, response):
        self.assertEqual(200, response.status_code)
        self.assertEqual('reload', response.json()[0]['function'])
        self.user.refresh_from_db()
        self.assertEqual('After', self.user.first_name)

    def assertRefused(self, url, reason):
        with self.assertLogs(LOGGER, 'WARNING') as logged:
            response = self.post_name(url)

        self.assertEqual(b'refused', response.content)
        self.assertIn(reason, logged.output[0])
        self.user.refresh_from_db()
        self.assertEqual('Before', self.user.first_name)


class ASubmittedFormIsSavedOnlyWhereTheModalSaves(ModalPostTestBase):

    def test_an_edit_saves(self):
        self.assertSaved(self.post_name(f'/name/pk-{self.user.pk}/'))

    def test_an_add_saves(self):
        response = self.post('/name/-/', username='two', first_name='New')

        self.assertEqual('reload', response.json()[0]['function'])
        self.assertEqual('New', User.objects.get(username='two').first_name)

    def test_an_edit_the_modal_does_not_allow_falls_back_to_view_and_does_not_save(self):
        self.assertRefused(f'/no-edit/pk-{self.user.pk}/', 'open to view')

    def test_a_view_the_url_asks_for_does_not_save(self):
        for mode in ('view', 'viewedit'):
            with self.subTest(mode=mode):
                self.assertRefused(f'/name/pk-{self.user.pk}-modal-{mode}/', 'open to view')

    def test_a_view_the_modal_chooses_does_not_save(self):
        self.assertRefused(f'/only-view/pk-{self.user.pk}/', 'open to view')

    def test_edit_delete_granted_by_the_delete_permission_saves_no_edit(self):
        for slug in (f'pk-{self.user.pk}', f'pk-{self.user.pk}-modal-delete'):
            with self.subTest(slug=slug):
                self.assertRefused(f'/delete-not-edit/{slug}/', 'permission_edit')

    def test_edit_delete_and_delete_save_for_a_user_who_may_edit(self):
        for slug in (f'pk-{self.user.pk}', f'pk-{self.user.pk}-modal-delete'):
            with self.subTest(slug=slug):
                User.objects.filter(pk=self.user.pk).update(first_name='Before')

                self.assertSaved(self.post_name(f'/delete-and-edit/{slug}/'))

    def test_a_permission_method_is_asked_about_the_edit(self):
        url = f'/by-method/pk-{self.user.pk}/'
        self.assertSaved(self.post_name(url))

        User.objects.filter(pk=self.user.pk).update(first_name='Before')
        with mock.patch.object(ByMethodModal, 'allowed', (PROCESS_EDIT_DELETE,)):
            self.assertRefused(url, 'permission_edit')
        with mock.patch.object(ByMethodModal, 'allowed', ()):
            self.assertRefused(url, 'open to view')

    def test_an_add_whose_object_is_already_saved_does_not_save(self):
        self.assertRefused('/add-over-a-row/-/', 'already saved')

    def test_buttons_are_answered_in_view_mode(self):
        response = self.post(f'/no-edit/pk-{self.user.pk}/', button='ping')

        self.assertEqual('pong', response.json()[0]['function'])


class AUrlsOwnPkOpensTheModalAsAnEdit(ModalPostTestBase):

    def test_it_saves_the_row_for_a_user_who_may_edit(self):
        self.assertSaved(self.post_name(f'/name-by-pk/{self.user.pk}/'))
        self.assertEqual(1, User.objects.count())

    def test_it_is_refused_where_the_modal_does_not_allow_edits(self):
        self.assertRefused(f'/no-edit-by-pk/{self.user.pk}/', 'open to view')


@override_settings(INSTALLED_APPS=[*INSTALLED_APPS, 'django_modals'])
class TheEditButtonOpensTheEditFormOnlyToAUserWhoMayEdit(ModalPostTestBase):
    """The view-edit modal's Edit button, drawn with the package's own templates."""

    def press(self, url):
        return self.post(url, button='make_edit')

    def redrawn(self, url):
        """The url the redrawn modal posts to, and whether it has a Delete button."""
        html = self.press(url).json()[0]['html']
        return re.search(r'data-url="([^"]+)"', html).group(1), 'modal-delete' in html

    def test_a_user_who_may_edit_gets_it_without_delete_where_delete_is_not_allowed(self):
        url, has_delete = self.redrawn(f'/name/pk-{self.user.pk}-modal-viewedit/')

        self.assertEqual((f'/name/pk-{self.user.pk}-modal-edit/', False), (url, has_delete))
        self.assertSaved(self.post_name(url))

    def test_a_user_who_may_edit_and_delete_gets_delete_too(self):
        url, has_delete = self.redrawn(f'/delete-and-edit/pk-{self.user.pk}-modal-viewedit/')

        self.assertEqual((f'/delete-and-edit/pk-{self.user.pk}-modal-editdelete/', True), (url, has_delete))
        self.assertSaved(self.post_name(url))

    def test_a_user_who_may_not_is_refused(self):
        for url in (f'/no-edit/pk-{self.user.pk}-modal-viewedit/', f'/only-view/pk-{self.user.pk}/'):
            with self.subTest(url=url):
                self.assertEqual(b'refused', self.press(url).content)


@override_settings(INSTALLED_APPS=[*INSTALLED_APPS, 'django_modals'])
class AUrlsOwnPkIsDrawnAsAnEdit(ModalPostTestBase):
    """Titled as an edit, with a Delete button only where ``permission_delete`` allows one."""

    def draw(self, url):
        html = self.client.get(url, HTTP_X_REQUESTED_WITH='XMLHttpRequest').content.decode()
        title = re.search(r'class="modal-title[^"]*"[^>]*>\s*([^<]*?)\s*<', html).group(1)
        return title, 'modal-delete' in html

    def test_without_delete_where_delete_is_not_allowed(self):
        self.assertEqual(('Edit User', False), self.draw(f'/name-by-pk/{self.user.pk}/'))

    def test_with_delete_where_it_is_allowed(self):
        self.assertEqual(('Edit User', True), self.draw(f'/delete-and-edit-by-pk/{self.user.pk}/'))


class AnAddSavesOnlyTheSlugFieldsListed(ModalPostTestBase):

    def test_a_key_not_listed_is_not_saved(self):
        self.post('/listed/last_name-Lee-email-someone@example.com/', username='two')

        self.assertEqual(('Lee', ''), User.objects.values_list('last_name', 'email').get(username='two'))

    def test_with_none_listed_every_key_is_saved(self):
        self.post('/every-key/last_name-Lee-email-someone@example.com/', username='two')

        self.assertEqual(
            ('Lee', 'someone@example.com'), User.objects.values_list('last_name', 'email').get(username='two')
        )


class ANewObjectTakesOnlyTheSlugFieldsListed(SimpleTestCase):

    @staticmethod
    def modal_for(model, slug_fields=None, **slug):
        modal = ModelFormModal()
        modal.model = model
        modal.slug_fields = slug_fields
        modal.slug = slug
        modal.kwargs = {}
        modal.request = RequestFactory().get('/')
        modal.request.user = AnonymousUser()
        modal.process_slug_kwargs()
        return modal

    def test_with_none_listed_every_key_is_taken(self):
        user = self.modal_for(User, first_name='Ann', last_name='Lee').object

        self.assertEqual(('Ann', 'Lee'), (user.first_name, user.last_name))

    def test_only_the_listed_keys_are_taken(self):
        with self.assertLogs(LOGGER, 'DEBUG') as logged:
            modal = self.modal_for(User, ('first_name',), first_name='Ann', last_name='Lee')

        self.assertEqual(('Ann', ''), (modal.object.first_name, modal.object.last_name))
        self.assertNotIn('last_name', modal.initial)
        # Still there for the modal's own code.
        self.assertEqual('Lee', modal.slug['last_name'])
        self.assertIn("'last_name' is not in slug_fields", logged.output[0])

    def test_an_empty_list_takes_none(self):
        user = self.modal_for(User, (), first_name='Ann', last_name='Lee').object

        self.assertEqual(('', ''), (user.first_name, user.last_name))

    @isolate_apps('django_modals')
    def test_a_listed_foreign_key_is_taken(self):
        class Parent(models.Model):
            class Meta:
                app_label = 'django_modals'

        class Note(models.Model):
            parent = models.ForeignKey(Parent, on_delete=models.CASCADE)
            text = models.CharField(max_length=20)

            class Meta:
                app_label = 'django_modals'

        note = self.modal_for(Note, ('parent_id',), parent_id='5', text='x').object

        self.assertEqual(('5', ''), (note.parent_id, note.text))

    def test_a_many_to_many_key_is_shown_only_when_listed(self):
        self.assertNotIn('groups', self.modal_for(User, (), groups='3').initial)
        self.assertEqual(['3'], self.modal_for(User, ('groups',), groups='3').initial['groups'])

    def test_a_listed_key_that_sets_the_models_key_is_still_not_taken(self):
        user = self.modal_for(User, ('id', 'first_name'), id='7', first_name='Ann').object

        self.assertEqual((None, 'Ann'), (user.pk, user.first_name))

    def test_get_slug_fields_decides(self):
        class PerRequestModal(ModelFormModal):
            model = User

            def get_slug_fields(self):
                return ('last_name',) if self.request.GET.get('surname') else ()

        for query, expected in (({}, ''), ({'surname': '1'}, 'Lee')):
            with self.subTest(query=query):
                modal = PerRequestModal()
                modal.slug = {'last_name': 'Lee'}
                modal.kwargs = {}
                modal.request = RequestFactory().get('/', query)
                modal.request.user = AnonymousUser()
                modal.process_slug_kwargs()

                self.assertEqual(expected, modal.object.last_name)

