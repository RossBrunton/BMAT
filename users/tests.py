from unittest.mock import patch

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DataError
from django.test import TestCase
from django.urls import reverse

from bookmarks.models import Bookmark


class BookmarkImportTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("reader")
        self.client.force_login(self.user)

    def upload(self, contents, **options):
        upload = SimpleUploadedFile("bookmarks.html", contents, "text/html")
        return self.client.post(reverse("user:import"), {"file": upload, **options})

    def test_rejects_files_without_bookmarks(self):
        for contents in (
            b"not an export",
            b'<html><a href="https://example.org/">Home</a></html>',
            b'<!-- <DT><A HREF="https://example.org/">Example</A> -->',
            b"<DL><DT><H3>Empty folder</H3></DL>",
            b'<DT><A HREF="">No URL</A>',
        ):
            with self.subTest(contents=contents):
                response = self.upload(contents)
                self.assertEqual(response.status_code, 422)
                self.assertIn("file", response.context["importForm"].errors)
                self.assertFalse(Bookmark.objects.exists())

    def test_imports_bookmark_entries_and_optional_tags(self):
        contents = (
            b'<!DOCTYPE NETSCAPE-Bookmark-file-1>\n<DL><p>\n'
            b'<DT><A HREF="https://example.org/?a=1&amp;b=2" TAGS="books,art" '
            b'ADD_DATE="1700000000">Books &amp; Art</A>\n'
            b'<DD><a href="https://example.org/other">Description link</a>\n'
            b"<dt>\n<a href='https://example.org/two' tags='books'>Two</a></DL>"
        )
        self.assertRedirects(self.upload(contents, use_tags="on"), "/", fetch_redirect_response=False)
        self.assertEqual(Bookmark.objects.count(), 2)
        first = Bookmark.objects.get(url="https://example.org/?a=1&b=2")
        self.assertEqual(first.title, "Books & Art")
        self.assertEqual(first.added.timestamp(), 1700000000)
        self.assertCountEqual(first.tags.values_list("name", flat=True), ["books", "art"])
        self.assertEqual(Bookmark.objects.get(title="Two").tags.get().name, "books")

    def test_valid_file_without_tag_opt_in_can_be_imported_twice(self):
        contents = b'<DL><DT><A HREF="https://example.org/" TAGS="books">Books</A></DL>'
        for _ in range(2):
            self.assertRedirects(self.upload(contents), "/", fetch_redirect_response=False)
        self.assertFalse(Bookmark.objects.get().tags.exists())

    def test_bad_entry_does_not_leave_a_partial_import(self):
        first = b'<DL><DT><A HREF="https://example.org/">One</A>\n'
        for entry in (
            b'<DT><A HREF="https://example.org/two" ADD_DATE="999999999999999999999">Two</A></DL>',
            b'<DT><A HREF="https://example.org/two">Two',
            b'<DT><A HREF="https://example.org/two">Two<DT><A HREF="https://example.org/3">Three</A>',
            b'<DT><A HREF="">Two</A></DL>',
        ):
            with self.subTest(entry=entry):
                self.assertEqual(self.upload(first + entry).status_code, 422)
                self.assertFalse(Bookmark.objects.exists())

    def test_write_error_rolls_back_earlier_bookmarks(self):
        contents = (
            b'<DL><DT><A HREF="https://example.org/">One</A>\n'
            b'<DT><A HREF="https://example.org/two">Two</A></DL>'
        )
        with patch.object(Bookmark, "autotag_rules", side_effect=[None, DataError()]):
            self.assertEqual(self.upload(contents).status_code, 422)
        self.assertFalse(Bookmark.objects.exists())
