import mimetypes

from django.forms import ModelForm
from .models import Civilian_victims
from .models import Analysis_articles
from .models import Webinar
from .models import Photo_archive
from .models import Video_archive
from .models import Administrator
from .models import Tigray_woreda
from .models import Unverified_civilian
from django import forms
from django.utils import timezone
from django.utils import timezone
from captcha.fields import CaptchaField
# Summernote
from django_summernote.widgets import SummernoteWidget

from .admin_civilian_form import get_admin_civilian_woreda_names

IMAGE_ACCEPT = 'image/*,.avif,.heic,.heif'
IMAGE_HELP = 'AVIF, HEIC and HEIF are supported alongside JPG, PNG and WebP. The original file is kept unchanged.'


class ImageUploadInput(forms.ClearableFileInput):
    image_help = IMAGE_HELP

    def __init__(self, attrs=None):
        super().__init__({'class': 'form-control', 'accept': IMAGE_ACCEPT, **(attrs or {})})


class CivilianPhotoForm(forms.Form):
    photo = forms.ImageField(required=False, widget=ImageUploadInput)


class ArchiveSubmissionForm(forms.Form):
    photo = forms.FileField(
        widget=forms.FileInput(attrs={
            'class': 'form-control', 'id': 'file', 'accept': f'{IMAGE_ACCEPT},video/*',
        }),
        error_messages={'required': 'Choose a photo or video to send.'},
    )

    def clean_photo(self):
        upload = self.cleaned_data['photo']
        # Phone browsers sometimes report generic content types for media.
        guessed_type, _ = mimetypes.guess_type(upload.name)
        media_type = guessed_type or upload.content_type or ''
        if media_type.startswith('video/'):
            upload.content_type = media_type
            return upload
        return forms.ImageField().clean(upload)


class ProfilePictureForm(forms.Form):
    new_profile_picture = forms.ImageField(widget=ImageUploadInput)


class LoginCaptchaForm(forms.Form):
    captcha = CaptchaField()


class VictimPhotoDateFilters(forms.Form):
    date_from = forms.DateField(
        required=False,
        input_formats=['%Y-%m-%d'],
        error_messages={'invalid': 'Enter a valid start date.'},
    )
    date_to = forms.DateField(
        required=False,
        input_formats=['%Y-%m-%d'],
        error_messages={'invalid': 'Enter a valid end date.'},
    )

    def clean(self):
        dates = super().clean()
        start = dates.get('date_from')
        end = dates.get('date_to')
        if not self.errors and bool(start) != bool(end):
            raise forms.ValidationError('Select a start and end date.')
        if start and end and end < start:
            self.add_error('date_to', 'End date must be on or after the start date.')
        return dates


class Civilian_Victim_Form(ModelForm):
    class Meta:
        model = Civilian_victims
        fields = ['sender_fullname', 'sender_location', 'sender_email', 'sender_phone',
                 'full_name', 'age', 'gender', 'perpetrator', 'place_of_killing', 
                  'woreda', 'date_of_event', 'source', 'source_link', 'remark', 'picture', 'approval']
        widgets = {
            'picture': ImageUploadInput(),
            'sender_fullname': forms.TextInput(attrs={'class': 'form-control'}),
            'sender_location': forms.TextInput(attrs={'class': 'form-control'}),
            'sender_email': forms.EmailInput(attrs={'class': 'form-control'}),
            'sender_phone': forms.TextInput(attrs={'class': 'form-control', 'type': 'tel'}),
            'full_name': forms.TextInput(attrs={'class': 'form-control'}),
            'gender': forms.Select(attrs={'class': 'form-control'}),
            'age': forms.NumberInput(attrs={'class': 'form-control'}),
            'perpetrator': forms.Select(attrs={'class': 'form-control'}),
            'place_of_killing': forms.TextInput(attrs={'class': 'form-control'}),
            'woreda': forms.Select(attrs={'class': 'selectpicker form-control'}),
            'date_of_event': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'source': forms.TextInput(attrs={'class': 'form-control'}),
            'source_link': forms.TextInput(attrs={'class': 'form-control'}),
            'remark': forms.Textarea(attrs={'class': 'form-control', 'rows': '3'}),
        } 

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        woreda_field = self.fields['woreda']
        woreda_field.queryset = Tigray_woreda.objects.only(
            'woreda_name',
            'zone',
        )
        woreda_field.choices = [
            ('', woreda_field.empty_label),
            *[
                (woreda_name, woreda_name)
                for woreda_name in get_admin_civilian_woreda_names()
            ],
        ]

    def _get_validation_exclusions(self):
        exclusions = super()._get_validation_exclusions()
        # ModelChoiceField already validates the selected Woreda. Avoid the
        # model ForeignKey validator repeating the same existence query.
        exclusions.add('woreda')
        return exclusions

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.zone = self.cleaned_data['woreda'].zone
        if commit:
            instance.save()
        return instance

class Approve_Civilian_Victim_Form(ModelForm):
    class Meta:
        model = Civilian_victims
        fields = ['sender_fullname', 'sender_location', 'sender_email', 'sender_phone',
                 'full_name', 'age', 'gender', 'perpetrator', 'place_of_killing', 
                  'woreda', 'date_of_event', 'source', 'source_link', 'remark', 'picture', 'approval']
        widgets = {
            'picture': ImageUploadInput(),
            'sender_fullname': forms.TextInput(attrs={'class': 'form-control'}),
            'sender_location': forms.TextInput(attrs={'class': 'form-control'}),
            'sender_email': forms.EmailInput(attrs={'class': 'form-control'}),
            'sender_phone': forms.TextInput(attrs={'class': 'form-control'}),
            'full_name': forms.TextInput(attrs={'class': 'form-control'}),
            'gender': forms.Select(attrs={'class': 'form-control'}),
            'age': forms.NumberInput(attrs={'class': 'form-control'}),
            'perpetrator': forms.Select(attrs={'class': 'form-control'}),
            'place_of_killing': forms.TextInput(attrs={'class': 'form-control'}),
            'woreda': forms.Select(attrs={'class': 'selectpicker form-control'}),
            'date_of_event': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
            'source': forms.TextInput(attrs={'class': 'form-control'}),
            'source_link': forms.TextInput(attrs={'class': 'form-control'}),
            'remark': forms.Textarea(attrs={'class': 'form-control', 'rows': '3'}),
        }          

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.date_created = timezone.now()
        instance.zone = Tigray_woreda.objects.get(woreda_name = self.cleaned_data.get('woreda')).zone
        instance.approval = True
        if commit:
            instance.save()
        return instance

class AnalysisArticleForm(forms.ModelForm):
    class Meta:
        model = Analysis_articles
        fields = [
            'title',
            'thumbnail',
            'content',
            'endf_related',
            'personal_account',
            'approval',
            'draft'
        ]

        widgets = {
            'title': forms.TextInput(
                attrs={
                    'class': 'form-control',
                    'placeholder': 'Article title',
                    'required': 'required',
                    'id': 'title-input'
                }
            ),
            'thumbnail': ImageUploadInput({'id': 'thumbnail-input'}),
            'content': SummernoteWidget(),  # WYSIWYG editor
            'endf_related': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'personal_account': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'approval': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
            'draft': forms.CheckboxInput(attrs={'class': 'form-check-input'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Optional: Customize labels
        self.fields['title'].label = 'Title'
        self.fields['thumbnail'].label = 'Thumbnail'
        self.fields['content'].label = 'Content'
        self.fields['endf_related'].label = 'ENDF Related'
        self.fields['personal_account'].label = 'Personal Account'
        self.fields['approval'].label = 'Approval'
        self.fields['draft'].label = 'Draft'

class Webinar_discussion_Form(forms.ModelForm):
  class Meta:
    model = Webinar
    fields = ['webinar_title', 'webinar_content', 'webinar_video_url']
    widgets = {
      'webinar_title': forms.Textarea(attrs={'class': 'form-control', 'rows': '2'}),
      'webinar_content': SummernoteWidget(),
      'webinar_video_url': forms.TextInput(attrs={'class': 'form-control'}),
    }

class Approve_Analysis_Form(forms.ModelForm):
  class Meta:
    model = Analysis_articles
    fields = ['title', 'thumbnail', 'content', 'endf_related', 'personal_account', 'approval']
    widgets = {
      'thumbnail': ImageUploadInput(),
      'title': forms.Textarea(attrs={'class': 'form-control', 'rows': '2'})
    }      

  def save(self, commit=True):
      instance = super().save(commit=False)
      instance.approval = True
      instance.date_created = timezone.now()
      if commit:
          instance.save()
      return instance

class Photo_Archive_Form(forms.ModelForm):
  class Meta:
    model = Photo_archive
    fields = ['location', 'woreda', 'date_of_event', 'description', 'photo', 'categories', 'graphic']
    widgets = {
      'location': forms.TextInput(attrs={'class': 'form-control'}),
      'woreda': forms.Select(attrs={'class': 'selectpicker form-control'}),
      'date_of_event': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
      'description': forms.Textarea(attrs={'class': 'form-control', 'rows': '3'}),
      'photo': ImageUploadInput(),
      'categories': forms.SelectMultiple(attrs={
          'class': 'selectpicker form-control',
          'data-placeholder': 'Select one or more categories',
          'data-close-on-select': 'false',
          'data-width': '100%',
      }),
      'graphic': forms.CheckboxInput(),
    }

class Video_Archive_Form(forms.ModelForm):
  class Meta:
    model = Video_archive
    fields = ['location', 'woreda', 'date_of_event', 'description', 'online_link']
    widgets = {
      'location': forms.TextInput(attrs={'class': 'form-control'}),
      'woreda': forms.Select(attrs={'class': 'selectpicker form-control'}),
      'date_of_event': forms.DateInput(attrs={'class': 'form-control', 'type': 'date'}),
      'online_link': forms.TextInput(attrs={'class': 'form-control'}),
      'description': forms.Textarea(attrs={'class': 'form-control', 'rows': '3'})
    }
    
class Unverified_civilian_form(forms.ModelForm):
  class Meta:
    model = Unverified_civilian
    fields = ['location', 'number_of_civilian', 'perpetrator', 'woreda', 'source', 'source_link', 'remark']
    widgets = {
      'location': forms.TextInput(attrs={'class': 'form-control'}),
      'number_of_civilian': forms.NumberInput(attrs={'class': 'form-control'}),
      'perpetrator': forms.Select(attrs={'class': 'form-control'}),
      'woreda': forms.Select(attrs={'class': 'selectpicker form-control'}),
      'source': forms.TextInput(attrs={'class': 'form-control'}),
      'source_link': forms.TextInput(attrs={'class': 'form-control'}),
      'remark': forms.Textarea(attrs={'class': 'form-control', 'rows': '3'}),
    }

  def __init__(self, *args, **kwargs):
    super().__init__(*args, **kwargs)
    woreda_field = self.fields['woreda']
    woreda_field.queryset = Tigray_woreda.objects.only(
      'woreda_name',
      'zone',
    )
    woreda_field.choices = [
      ('', woreda_field.empty_label),
      *[
        (woreda_name, woreda_name)
        for woreda_name in get_admin_civilian_woreda_names()
      ],
    ]

  def _get_validation_exclusions(self):
    exclusions = super()._get_validation_exclusions()
    # ModelChoiceField has already validated the selected Woreda.
    exclusions.add('woreda')
    return exclusions

  def save(self, commit=True):
    instance = super().save(commit=False)
    instance.zone = self.cleaned_data['woreda'].zone
    if commit:
        instance.save()
    return instance

class Administrator_form(forms.ModelForm):
  class Meta:
    model = Administrator
    fields = ['civilian_role', 'analysis_role']
