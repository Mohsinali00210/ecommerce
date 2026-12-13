from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from rest_framework.permissions import AllowAny
from django.shortcuts import get_object_or_404

from .serializers import EmailRegisterSerializer
from .models import User
from django.contrib.auth.decorators import login_required

from django.http import JsonResponse, HttpResponseForbidden
from django.core.cache import cache
from django_ratelimit.decorators import ratelimit
from django.views.decorators.http import require_POST
from django.utils.decorators import method_decorator

class EmailRegisterView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = EmailRegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        return Response(
            {
                "message": "Registration successful. Please verify your email.",
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "isEmailVerified": user.is_email_verified
                },
                "tokens": serializer.data["tokens"]
            },
            status=status.HTTP_201_CREATED
        )

class VerifyEmailView(APIView):
    permission_classes = [AllowAny]

    def get(self, request, token):
        user = get_object_or_404(User, email_verification_token=token)

        if user.email_verification_expiry < timezone.now():
            return Response(
                {"error": "Verification token has expired"},
                status=status.HTTP_400_BAD_REQUEST
            )

        user.is_email_verified = True
        user.email_verification_token = None
        user.email_verification_expiry = None
        user.save()

        return Response(
            {"message": "Email verified successfully"},
            status=status.HTTP_200_OK
        )
# class ResendVerificationEmailView(APIView):
#     permission_classes = [AllowAny]

#     def post(self, request):
#         email = request.data.get("email")

#         user = get_object_or_404(User, email=email)

#         if user.is_email_verified:
#             return Response(
#                 {"message": "Email already verified"},
#                 status=status.HTTP_400_BAD_REQUEST
#             )

#         user.generate_email_verification()
#         send_verification_email(user)

#         return Response(
#             {"message": "Verification email resent"},
#             status=status.HTTP_200_OK
#         )



from django.shortcuts import render, redirect
from django.contrib.auth import authenticate, login

@ratelimit(key="ip", rate="10/5m", method="POST", block=True)
@ratelimit(key="post:username", rate="5/5m", method="POST", block=True)
def login_view(request):
    error = None

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(request, email=username, password=password)
        if user is not None:
            login(request, user)
            next_url = _get_safe_next(request)
            if next_url:
                return redirect(next_url)
            # Staff go to the admin dashboard, customers to the shop
            if user.is_staff:
                return redirect("admin_dashboard")
            return redirect("home:home")
        else:
            error = "Invalid username or password"

    info = None
    if request.GET.get("expired"):
        info = "Your session expired. Please sign in again."
    return render(request, "Login.html", {"error": error, "info": info})
from django.utils.http import url_has_allowed_host_and_scheme
from urllib.parse import urlparse


AUTH_PATHS = ("/api/v1/login", "/api/v1/register", "/api/v1/logout", "/api/v1/forgot-password",
              "/api/v1/reset-password", "/accounts/")


def _get_safe_next(request):
    """Return a safe same-site path to redirect to, or None.

    Order: explicit ?next / POST next, then the page the login modal was opened
    on (Referer). Auth pages themselves are never a target - the login page used
    to send people straight back to the login page. A Referer that *is* the
    login page contributes its own ?next= instead."""
    from urllib.parse import parse_qs
    candidate = request.POST.get("next") or request.GET.get("next")

    if not candidate:
        referer = request.META.get("HTTP_REFERER")
        if referer:
            parsed = urlparse(referer)
            if parsed.path.startswith(AUTH_PATHS):
                candidate = (parse_qs(parsed.query).get("next") or [None])[0]
            else:
                candidate = parsed.path + (f"?{parsed.query}" if parsed.query else "")

    if candidate and urlparse(candidate).path.startswith(AUTH_PATHS):
        return None
    if candidate and url_has_allowed_host_and_scheme(
        candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return None

@require_POST
@ratelimit(key="ip", rate="10/5m", method="POST", block=True)
@ratelimit(key="post:username", rate="5/5m", method="POST", block=True)
def login_api(request):
    username = request.POST.get("username")
    password = request.POST.get("password")

    user = authenticate(request, email=username, password=password)

    if user is not None:
        login(request, user)

        next_url = _get_safe_next(request)
        if next_url:
            redirect_url = next_url
        elif user.is_staff:
            redirect_url = "/Adminpanel/"
        else:
            redirect_url = "/"

        return JsonResponse({"success": True, "redirect": redirect_url})

    return JsonResponse({
        "success": False,
        "message": "Invalid username or password"
    }, status=400)
from django.contrib import messages
from django.contrib.auth.hashers import make_password

@ratelimit(key="ip", rate="10/h", method="POST", block=True)
def register_view(request):
    error = None
    # Pre-fill dictionary
    initial_data = {
        "full_name": "",
        "email": "",
        "mobile": ""
    }

    if request.method == "POST":
        full_name = request.POST.get("full_name")
        email = request.POST.get("email")
        mobile = request.POST.get("mobile")
        password1 = request.POST.get("password1")
        password2 = request.POST.get("password2")

        # Preserve entered values
        initial_data = {
            "full_name": full_name,
            "email": email,
            "mobile": mobile
        }

        # Validation (same rules as the sign-up pop-up: adminpanel/validation.py + Django password rules)
        from django.contrib.auth.password_validation import validate_password
        from django.core.exceptions import ValidationError as _VE

        from adminpanel import spam
        from adminpanel import validation as v
        values, errors = v.collect({
            "full_name": lambda: v.person_name(full_name, "Full name"),
            "email": lambda: v.email(email),
            "mobile": lambda: v.pk_mobile(mobile, required=False),
        })
        spam_error = spam.check(request, "signup")
        if spam_error:
            error = spam_error
        elif errors:
            error = next(iter(errors.values()))
        elif not password1:
            error = "Password is required."
        elif password1 != password2:
            error = "Passwords do not match."
        elif User.objects.filter(email__iexact=values["email"]).exists():
            error = "Email is already registered."
        elif values["mobile"] and User.objects.filter(mobile=values["mobile"]).exists():
            error = "Mobile number is already registered."
        else:
            try:
                validate_password(password1, User(email=values["email"], full_name=values["full_name"]))
            except _VE as exc:
                error = " ".join(exc.messages)
        if request.method == "POST" and error is None:
            full_name, email, mobile = values["full_name"], values["email"], values["mobile"] or None
            # Create user
            user = User(
                full_name=full_name,
                email=email,
                mobile=mobile,
                password=make_password(password1)
            )
            user.save()
            messages.success(request, "Account created successfully! Please login.")
            return redirect("login")

    return render(request, "register.html", {"error": error, "data": initial_data})
from django.http import JsonResponse
from django.contrib.auth.hashers import make_password
from django.views.decorators.http import require_POST

from django.core.validators import validate_email
from django.core.exceptions import ValidationError

@require_POST
@ratelimit(key="ip", rate="10/h", method="POST", block=True)
def register_api(request):
    from adminpanel import spam
    spam_error = spam.check(request, "signup")
    if spam_error:
        return JsonResponse({"success": False, "field": None, "message": spam_error})

    full_name = request.POST.get("full_name", "").strip()
    email = request.POST.get("email", "").strip().lower()
    mobile = request.POST.get("mobile", "").strip()
    password1 = request.POST.get("password1", "")
    password2 = request.POST.get("password2", "")


    # -----------------------------------------
    # FULL NAME
    # -----------------------------------------

    if not full_name:

        return JsonResponse({
            "success": False,
            "field": "full_name",
            "message": "Full name is required."
        })


    from adminpanel import validation as _v
    try:
        full_name = _v.person_name(full_name, "Full name")
    except ValidationError as exc:
        return JsonResponse({"success": False, "field": "full_name", "message": exc.messages[0]})


    # -----------------------------------------
    # EMAIL
    # -----------------------------------------

    if not email:

        return JsonResponse({
            "success": False,
            "field": "email",
            "message": "Email is required."
        })


    try:
        validate_email(email)

    except ValidationError:

        return JsonResponse({
            "success": False,
            "field": "email",
            "message": "Please enter a valid email address."
        })


    if User.objects.filter(email__iexact=email).exists():

        return JsonResponse({
            "success": False,
            "field": "email",
            "message": "Email is already registered."
        })


    # -----------------------------------------
    # MOBILE
    # -----------------------------------------

    if mobile:

        from adminpanel import validation
        try:
            mobile = validation.pk_mobile(mobile)     # 0300-1234567 / +92 300 ... -> 03001234567
        except ValidationError as exc:
            return JsonResponse({"success": False, "field": "mobile", "message": exc.messages[0]})


        if User.objects.filter(mobile=mobile).exists():

            return JsonResponse({
                "success": False,
                "field": "mobile",
                "message": "Mobile number is already registered."
            })


    # -----------------------------------------
    # PASSWORD
    # -----------------------------------------

    if not password1:

        return JsonResponse({
            "success": False,
            "field": "password1",
            "message": "Password is required."
        })


    if len(password1) < 8:

        return JsonResponse({
            "success": False,
            "field": "password1",
            "message": "Password must contain at least 8 characters."
        })


    # -----------------------------------------
    # CONFIRM PASSWORD
    # -----------------------------------------

    if not password2:

        return JsonResponse({
            "success": False,
            "field": "password2",
            "message": "Please confirm your password."
        })


    if password1 != password2:

        return JsonResponse({
            "success": False,
            "field": "password2",
            "message": "Passwords do not match."
        })


    from django.contrib.auth.password_validation import validate_password
    try:
        validate_password(password1, User(email=email, full_name=full_name))
    except ValidationError as exc:
        return JsonResponse({"success": False, "field": "password1", "message": " ".join(exc.messages)})

    # -----------------------------------------
    # CREATE USER
    # -----------------------------------------

    user=User.objects.create(
        full_name=full_name,
        email=email,
        mobile=mobile or None,          # empty = no number (the column is unique)
        password=make_password(password1)
    )
    login( request, user, backend="django.contrib.auth.backends.ModelBackend" )

    # -----------------------------------------
    # SUCCESS
    # -----------------------------------------

    return JsonResponse({
        "success": True,
        "message": "Account created successfully.",
        "redirect_url": "/login/"
    })

from django.contrib.auth import logout

def logout_view(request):
    logout(request)
    response = redirect("login")
    # Wipe API tokens the shop keeps in the browser (localStorage/sessionStorage).
    response["Clear-Site-Data"] = '"storage"'
    return response



from rest_framework import viewsets,permissions
from rest_framework.decorators import action
from .serializers import UserSerializer


class UserViewSet(viewsets.ModelViewSet):

    queryset = User.objects.prefetch_related("roles")
    serializer_class = UserSerializer
    # Staff only: this lists every account and can block/unblock users.
    permission_classes = [permissions.IsAdminUser]


    def list(self, request):
        users = self.get_queryset().order_by("-date_joined")
        serializer = self.get_serializer(users, many=True)
        return Response(serializer.data)


    @action(detail=True, methods=["post"])
    def toggle_status(self, request, pk=None):
        """
        Toggle the user's active status (block/unblock).
        """
        user = self.get_object()
        user.is_active = not user.is_active
        user.save()
        status_str = "unblocked" if user.is_active else "blocked"
        return Response({
            "message": f"User has been {status_str}.",
            "is_active": user.is_active
        })
    @action(detail=True, methods=["post"])
    def block(self, request, pk=None):

        user = self.get_object()
        user.is_active = False
        user.save()

        return Response({"message": "User blocked"})


    @action(detail=True, methods=["post"])
    def unblock(self, request, pk=None):

        user = self.get_object()
        user.is_active = True
        user.save()

        return Response({"message": "User unblocked"})




@login_required
def users_page(request):
    if not request.user.is_staff:
        return HttpResponseForbidden("Staff only.")

    return render(request, "users.html")



from .models import User, Address
from Web.models import UserWallet, UserWalletTransaction

@login_required
def profile_view(request):
    user = request.user
    addresses = user.addresses.all()
    
    # Wallet info (assuming you have Wallet and WalletTransaction models)
    wallet = getattr(user, 'UserWallet', None)  # OneToOneField relation
    transactions = UserWalletTransaction.objects.filter(wallet=UserWallet).order_by('-date') if wallet else []

    context = {
        'user': user,
        'addresses': addresses,
        'wallet': wallet,
        'transactions': transactions,
    }
    return render(request, 'Profile.html', context)

@login_required
@require_POST
def update_profile_ajax(request):
    """
    Update user's profile via AJAX
    """
    user = request.user

    # Get data from POST
    full_name = request.POST.get('full_name')
    email = request.POST.get('email')
    mobile = request.POST.get('mobile')
    dob = request.POST.get('dob')
    gender = request.POST.get('gender')

    # Basic validation (optional: you can enhance)
    if not full_name or not email or not mobile:
        return JsonResponse({"status": "error", "message": "Full name, email, and mobile are required."})

    # Update user
    user.full_name = full_name
    user.email = email
    user.mobile = mobile
    user.dob = dob if dob else None
    user.gender = gender
    user.save()

    return JsonResponse({"status": "success", "message": "Profile updated successfully."})


def manual_account_login_required(request):
    return render(
        request,
        "account/manual_account_login_required.html"
    )

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.shortcuts import redirect, render
from django.utils import timezone

from .utils import generate_otp, send_templated_email
from .models import OTP  # adjust import path to match your app

User = get_user_model()


OTP_MAX_ATTEMPTS = 5


def _otp_fail_key(email):
    return f"otp_fail:{(email or '').lower()}"


@ratelimit(key="ip", rate="5/15m", method="POST", block=True)
def forgot_password(request):
    error = None

    if request.method == "POST":
        email = request.POST.get("email", "").strip().lower()
        user = User.objects.filter(email__iexact=email).first()

        if user:
            otp = generate_otp(user, "RESET_PASSWORD")
            send_templated_email(
                to_email=user.email,
                subject="Reset your Shan Zee password",
                template_name="reset_password_otp.html",
                context={
                    "user": user,
                    "code": otp.code,
                    "valid_minutes": 10,
                },
            )

        # Same response whether or not the email exists — don't leak which
        # addresses are registered by responding differently for each.
        request.session["reset_email"] = email
        return redirect("reset-password")

    return render(request, "ForgotPassword.html", {"error": error})


@ratelimit(key="ip", rate="20/15m", method="POST", block=True)
def reset_password(request):
    email = request.session.get("reset_email")
    if not email:
        return redirect("forgot-password")

    error = None

    if request.method == "POST":
        code = request.POST.get("code", "").strip()
        password1 = request.POST.get("password1", "")
        password2 = request.POST.get("password2", "")

        user = User.objects.filter(email__iexact=email).first()
        otp = (
            OTP.objects.filter(user=user, purpose="RESET_PASSWORD", code=code).order_by("-created_at").first()
            if user else None
        )

        fails = cache.get(_otp_fail_key(email), 0)
        if fails >= OTP_MAX_ATTEMPTS:
            # Too many wrong codes: burn the current code so it can't be brute-forced.
            if user:
                OTP.objects.filter(user=user, purpose="RESET_PASSWORD").delete()
            cache.delete(_otp_fail_key(email))
            error = "Too many wrong codes. Please request a new code."
        elif not user or not otp:
            cache.set(_otp_fail_key(email), fails + 1, 15 * 60)
            error = "Invalid verification code."
        elif otp.expires_at < timezone.now():
            error = "This code has expired. Please request a new one."
        elif len(password1) < 8:
            error = "Password must be at least 8 characters."
        elif password1 != password2:
            error = "Passwords do not match."
        else:
            user.set_password(password1)
            user.save(update_fields=["password"])
            otp.delete()
            cache.delete(_otp_fail_key(email))
            del request.session["reset_email"]
            messages.success(request, "Password reset successfully. Please log in.")
            return redirect("login")

    return render(request, "ResetPassword.html", {"error": error, "email": email})


@ratelimit(key="ip", rate="3/10m", block=True)
def resend_reset_otp(request):
    """Optional: lets the reset-password page offer a 'Resend code' link
    without sending the user back through the email-entry step."""
    email = request.session.get("reset_email")
    if not email:
        return redirect("forgot-password")

    user = User.objects.filter(email__iexact=email).first()
    if user:
        otp = generate_otp(user, "RESET_PASSWORD")
        cache.delete(_otp_fail_key(email))
        send_templated_email(
            to_email=user.email,
            subject="Your new Shan Zee verification code",
            template_name="reset_password_otp.html",
            context={"user": user, "code": otp.code, "valid_minutes": 10},
        )

    messages.success(request, "A new code has been sent to your email.")
    return redirect("reset-password")


from django.db.models import Count
from django.utils import timezone
from datetime import timedelta
from django.views.decorators.http import require_POST
from django.contrib import messages
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect, render


@login_required
def UserListView(request):
    if not request.user.is_staff:
        return HttpResponseForbidden("Staff only.")

    users = (
        User.objects
        .annotate(
            address_count=Count("addresses", distinct=True),
            order_count=Count("orders", distinct=True),
        )
        .select_related("wallet")
        .order_by("-date_joined")
    )

    return render(request, "UserList.html", {"users": users})


@login_required
@require_POST
def block_user(request, user_id):
    if not request.user.is_staff:
        return HttpResponseForbidden("Staff only.")

    user = get_object_or_404(User, id=user_id)

    block_type = request.POST.get("block_type")
    reason = request.POST.get("reason", "")

    if block_type not in dict(User.BLOCK_TYPE_CHOICES):
        messages.error(request, "Invalid block type.")
        return redirect("UserList")

    user.is_blocked_from_ordering = True
    user.block_type = block_type
    user.block_reason = reason

    if block_type == "temporary":
        try:
            days = int(request.POST.get("duration_days", 1))
        except (TypeError, ValueError):
            days = 1
        user.blocked_until = timezone.now() + timedelta(days=days)
    else:
        user.blocked_until = None

    user.save(update_fields=["is_blocked_from_ordering", "block_type", "block_reason", "blocked_until"])
    messages.success(request, f"{user.full_name or user.email} has been blocked ({block_type}).")

    return redirect("UserList")


@login_required
@require_POST
def unblock_user(request, user_id):
    if not request.user.is_staff:
        return HttpResponseForbidden("Staff only.")

    user = get_object_or_404(User, id=user_id)
    user.is_blocked_from_ordering = False
    user.block_type = None
    user.blocked_until = None
    user.block_reason = ""
    user.save(update_fields=["is_blocked_from_ordering", "block_type", "blocked_until", "block_reason"])

    messages.success(request, f"{user.full_name or user.email} has been unblocked.")
    return redirect("UserList")