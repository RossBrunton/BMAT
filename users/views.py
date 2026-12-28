""" View functions for user management """

from django.contrib.auth import logout as alogout, login as alogin, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm, PasswordChangeForm
from django.db import DataError, transaction
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render, redirect
from django.template.response import TemplateResponse
from django.views.decorators.http import require_POST
from django.urls import reverse

from django.conf import settings
from bookmarks.models import Bookmark
from tags import makeslug
from tags.models import Tag
from users.forms import ImportForm, CustomUserCreationForm, SettingsForm, EmailForm, ThemeForm
from users.utils import clean_trial, make_trial_user

import random
import string
from datetime import datetime, timezone
from html.parser import HTMLParser


def _make_context(request, form_name, form_value):
    ctx = {}
    
    # TODO: Is creating forms expensive
    ctx["area"] = "user"
    ctx["importForm"] = ImportForm()
    ctx["import_preview_limit"] = settings.FILE_UPLOAD_MAX_MEMORY_SIZE
    ctx["pass_form"] = PasswordChangeForm(request.user)
    ctx["email_form"] = EmailForm(instance=request.user)
    ctx["settings_form"] = SettingsForm(instance=request.user.settings)
    ctx["theme_form"] = ThemeForm(instance=request.user.settings)
    
    ctx[form_name] = form_value
    
    return ctx

@login_required
def home(request, note=""):
    """ The settings page for users
    
    If you post a SettingsForm to this, it will be saved. In all cases, it renders index.html to provide the user some
    account managment things.
    
    This view may also take a note, in which case the note will be displayed at the top of the page and the request
    will run as if it were a GET.
    """
    if request.method == "POST" and not note:
        form = SettingsForm(request.POST, instance=request.user.settings)
        if form.is_valid():
            form.save()
            note = "Settings Updated Successfully"
        
    else:
        form = SettingsForm(instance=request.user.settings)
    
    ctx = _make_context(request, "settings_form", form)
    ctx["note"] = note
    
    return TemplateResponse(request, "users/index.html", ctx)


@login_required
def pass_change(request):
    """ The password change page
    
    If you pass it a Django PasswordChangeForm, it will save it, and display a message. If it fails, it renders the
    users home page.
    """
    if request.method == "POST":
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            form.save()
            return home(request, "Password Changed Successfully")
    
    else:
        form = PasswordChangeForm(instance=request.user)
    
    ctx = _make_context(request, "pass_form", form)
    
    return TemplateResponse(request, "users/index.html", ctx)

@login_required
def email_change(request):
    """ The email change page
    
    If you pass it an EmailForm, it will save it, and display a message. If it fails, it renders the users home page.
    """
    if request.method == "POST":
        form = EmailForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            return home(request, "Email Changed Successfully")
    
    else:
        form = EmailForm(instance=request.user)
    
    ctx = _make_context(request, "email_form", form)
    
    return TemplateResponse(request, "users/index.html", ctx)

@login_required
def theme_change(request):
    """ The theme change page
    
    If you pass it a ThemeForm, it will save it, and display a message. If it fails, it renders the users home page.
    """
    if request.method == "POST":
        form = ThemeForm(request.POST, instance=request.user.settings)
        if form.is_valid():
            form.save()
            return home(request, "Theme Changed Successfully")
    else:
        form = ThemeForm(instance=request.user.settings)
    
    ctx = _make_context(request, "theme_form", form)
    
    return TemplateResponse(request, "users/index.html", ctx)

@require_POST
@login_required
def importFile(request):
    """ When sent an ImportForm, will import the bookmarks from the file
    
    Outputs the users/index.html on error with the appropriate form. If it succeeds, it redirects to the home page. This
    behaviour should probably be changed at some point.
    """
    
    form = ImportForm(request.POST, request.FILES)
    if form.is_valid():
        upload = form.cleaned_data["file"]
        if upload.multiple_chunks():
            form.add_error("file", "File too large")
        else:
            try:
                _handle_import(upload.read(), form.cleaned_data["use_tags"], request.user)
            except (ValueError, OverflowError, OSError, DataError):
                form.add_error("file", "Choose a valid HTML bookmark export containing at least one bookmark.")
            else:
                return HttpResponseRedirect("/")

    ctx = _make_context(request, "importForm", form)
    return TemplateResponse(request, "users/index.html", ctx, status=422)


@require_POST
@login_required
def logout(request):
    """ Logs the user out and redirects them to the home page """
    alogout(request)
    
    return HttpResponseRedirect("/")

@login_required
def preview(request):
    """ The preview page for themes
    
    Set the theme with the "t" GET attribute
    """
    ctx = {}
    
    ctx["area"] = "bookmarks"
    ctx["preview_theme"] = request.GET.get("t", "light")
    ctx["bookmarks"] = Bookmark.by_user(request.user)[:5]
    
    return TemplateResponse(request, "users/preview.html", ctx)


def login(request):
    """ Either displays or handles a login request
    
    If an AuthenticationForm is posted, the user will be logged in and be redirect to the value of the "next" GET value
    if it exists, otherwise they will be redirected to the home page.
    
    If this page is requested via GET, it just displays a log in form.
    
    This also deletes any expired trial users, since I have no idea where else to put it.
    """
    if request.method == "POST":
        form = AuthenticationForm(request, data=request.POST)
        if form.is_valid():
            clean_trial()
            alogin(request, form.get_user())

            return HttpResponseRedirect(request.GET.get("next", reverse("bookmarks:home")))
    else:
        form = AuthenticationForm(request)

    register_form = CustomUserCreationForm()

    context = {
        'form': form,
        'reg_form': register_form,
        'can_register': settings.BMAT_ALLOW_REGISTER
    }
    
    return TemplateResponse(request, "users/login.html", context)


def register(request):
    """ Either registers a new user, displays a registration form or tells the user that they can't register
    
    If the setting BMAT_ALLOW_REGISTER is false, then this renders the template no_register.html and does nothing with
    any POST data.
    
    This uses the register.html template if users are allowed to register.
    """
    if not settings.BMAT_ALLOW_REGISTER:
        return render(request, "users/no_register.html", {})
    
    if request.method == "GET":
        return render(request, "users/register.html", {"form":CustomUserCreationForm()})
    
    elif request.method == "POST":
        f = CustomUserCreationForm(data=request.POST)
        
        if not f.is_valid():
            return render(request, "users/register.html", {"form":f})
        
        u = f.save(commit=False)
        
        u.email = f.cleaned_data.get("email", "")
        u.save()
        
        u = authenticate(username=u.username, password=f.cleaned_data["password1"])
        alogin(request, u)
    
    return redirect("/")


@require_POST
def make_trial(request):
    if not settings.BMAT_ALLOW_REGISTER:
        return render(request, "users/no_register.html", {})
    
    user = make_trial_user()
    alogin(request, user)
    
    return redirect("/")


@login_required
def upgrade(request):
    if not request.user.settings.is_trial:
        raise SuspiciousOperation
    
    if not settings.BMAT_ALLOW_REGISTER:
        return render(request, "users/no_register.html", {})
    
    if request.method == "POST":
        form = CustomUserCreationForm(data=request.POST)
        if form.is_valid():
            request.user.username = form.cleaned_data["username"]
            request.user.set_password(form.cleaned_data["password1"])
            request.user.email = form.cleaned_data.get("email", "")
            request.user.settings.is_trial = False
            request.user.settings.save()
            request.user.save()

            return HttpResponseRedirect(request.GET.get("next", "/"))
    else:
        form = CustomUserCreationForm()
    
    context = {
        "form": form,
        "upgrade": True
    }
    
    return TemplateResponse(request, "users/register.html", context)


class BookmarkParser(HTMLParser):
    """Read bookmark entries (<DT><A ...>title</A>) but not links in descriptions."""

    def __init__(self):
        super().__init__()
        self.bookmarks = []
        self.in_term = False
        self.link = None

    def _require_closed_link(self):
        if self.link is not None:
            raise ValueError("Incomplete bookmark")

    def handle_starttag(self, tag, attrs):
        # Browser exports usually omit the closing </DT>.
        if tag in ("dt", "dd", "dl", "h3"):
            self._require_closed_link()
            self.in_term = tag == "dt"
        elif self.in_term and tag == "a":
            self._require_closed_link()
            self.link = dict(attrs)
            self.title = []

    def handle_data(self, data):
        if self.link is not None:
            self.title.append(data)

    def handle_endtag(self, tag):
        if tag in ("dt", "dl"):
            self._require_closed_link()
            self.in_term = False
        elif tag == "a" and self.link is not None:
            url = (self.link.get("href") or "").strip()
            if not url:
                raise ValueError("Missing bookmark URL")
            title = "".join(self.title).strip() or url
            tags = (self.link.get("tags") or "").split(",")
            date = self.link.get("add_date") or ""
            added = datetime.fromtimestamp(int(date), timezone.utc) if date.isdigit() else None
            self.bookmarks.append((url, title, tags, added))
            self.link = None

    def close(self):
        super().close()
        self._require_closed_link()
        if not self.bookmarks:
            raise ValueError("No bookmarks found")


@transaction.atomic
def _handle_import(contents, use_tags, owner):
    parser = BookmarkParser()
    parser.feed(contents.decode("utf-8"))
    parser.close()

    for url, title, tags, added in parser.bookmarks:
        if Bookmark.objects.filter(owner=owner, url=url).exists():
            continue

        bm = Bookmark.objects.create(owner=owner, url=url, title=title)
        if added is not None:
            bm.added = added
            bm.save(update_fields=["added"])

        if use_tags:
            for name in map(str.strip, tags):
                if name:
                    tag, _ = Tag.objects.get_or_create(owner=owner, slug=makeslug(name), defaults={"name": name})
                    bm.tag(tag)
        bm.autotag_rules()
