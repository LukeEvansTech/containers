#!/usr/bin/env python3

"""
NVIDIA Onyx Switch Certificate Updater (JSON API)

Updates SSL/TLS certificates on NVIDIA Onyx switches via the JSON API.
Supports importing external certificates and setting them as the HTTPS certificate.
"""

import argparse
import hashlib
import http.client
import http.cookiejar
import json
import logging
import os
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

REQUEST_TIMEOUT = 30


class PostRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Custom redirect handler that preserves POST data on redirects to the same host"""

    @staticmethod
    def origin(url):
        """
        Split off the part of a URL that must stay the same on a redirect
        :param url: absolute URL
        :return: tuple of scheme, host name and port
        """
        parts = urllib.parse.urlsplit(url)
        return parts.scheme, parts.hostname, parts.port or 443

    def http_error_302(self, req, fp, code, msg, headers):
        """Check the location before urllib formats any redirect errors."""
        location = headers.get("location", headers.get("uri", ""))
        try:
            parts = urllib.parse.urlsplit(location)
        except ValueError:
            raise urllib.error.HTTPError(
                req.full_url, code, "invalid redirect location", headers, fp
            ) from None
        if parts.username is not None:
            raise urllib.error.HTTPError(
                req.full_url,
                code,
                "redirect with user information refused",
                headers,
                fp,
            )
        # Use a fixed message for schemes outside urllib's redirect set.
        if parts.scheme not in ("", "https", "http", "ftp"):
            raise urllib.error.HTTPError(
                req.full_url, code, "unsupported redirect scheme", headers, fp
            )
        return super().http_error_302(req, fp, code, msg, headers)

    http_error_301 = http_error_303 = http_error_307 = http_error_308 = http_error_302

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        """
        Override to preserve POST method and data on redirect, and to follow a redirect
        only over https to the host and port of the request
        """
        target = self.origin(newurl)
        parts = urllib.parse.urlsplit(newurl)
        if (
            parts.username is not None
            or target[0] != "https"
            or target != self.origin(req.full_url)
        ):
            host = parts.hostname or ""
            if ":" in host:
                host = f"[{host}]"
            port = f":{parts.port}" if parts.port is not None else ""
            raise urllib.error.HTTPError(
                req.full_url,
                code,
                f"redirect to {parts.scheme}://{host}{port} not followed, "
                "it is not https on the same host and port",
                headers,
                fp,
            )
        new_req = urllib.request.Request(
            newurl,
            data=req.data,
            headers=dict(req.headers.items()),
            method=req.get_method(),
        )
        return new_req


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """HTTPS connection that checks the certificate's fingerprint before it sends anything"""

    def __init__(self, host, fingerprints, **kwargs):
        super().__init__(host, **kwargs)
        self.fingerprints = fingerprints

    def connect(self):
        """
        Connect, then compare the SHA-256 of the DER certificate. http.client sends the
        request line, the headers and the body only after this returns
        """
        super().connect()
        certificate = self.sock.getpeercert(binary_form=True) or b""
        seen = hashlib.sha256(certificate).hexdigest()
        if seen not in self.fingerprints:
            self.close()
            raise OSError(f"certificate fingerprint {seen} is not the expected one")


class PinnedHTTPSHandler(urllib.request.HTTPSHandler):
    """HTTPS handler that opens each connection as a PinnedHTTPSConnection"""

    def __init__(self, context, fingerprints):
        super().__init__(context=context)
        self.context = context
        self.fingerprints = fingerprints

    def https_open(self, req):
        """Open one connection for one request"""
        return self.do_open(
            PinnedHTTPSConnection,
            req,
            context=self.context,
            fingerprints=self.fingerprints,
        )


class OnyxCertUpdater:
    """Certificate updater for NVIDIA Onyx switches via JSON API"""

    def __init__(
        self,
        hostname,
        username,
        password,
        debug=False,
        fingerprint=None,
        ca_file=None,
    ):
        """
        :param fingerprint: SHA-256 of the switch's certificate, 64 lower-case hex digits
        :param ca_file: PEM file to verify the switch's certificate and host name against.
            Raises OSError when it cannot be read or holds no certificate
        """
        self.hostname = hostname
        self.username = username
        self.password = password
        self.base_url = f"https://{hostname}"

        # Setup logging
        log_level = logging.DEBUG if debug else logging.INFO
        logging.basicConfig(
            level=log_level, format="%(asctime)s - %(levelname)s - %(message)s"
        )
        self.logger = logging.getLogger("OnyxCertUpdater")

        # With a CA file the context verifies the chain and the host name. Without one it
        # verifies neither, and a fingerprint is compared by PinnedHTTPSConnection
        self.ssl_context = ssl.create_default_context(cafile=ca_file)
        if ca_file is None:
            self.ssl_context.check_hostname = False
            self.ssl_context.verify_mode = ssl.CERT_NONE

        self.fingerprints = set()
        if fingerprint is None:
            https_handler = urllib.request.HTTPSHandler(context=self.ssl_context)
        else:
            self.fingerprints.add(fingerprint)
            https_handler = PinnedHTTPSHandler(self.ssl_context, self.fingerprints)

        # Setup cookie handling for session management
        self.cookie_jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(
            https_handler,
            urllib.request.HTTPCookieProcessor(self.cookie_jar),
            PostRedirectHandler(),
        )

    def login(self):
        """
        Login to switch via form-based authentication
        :return: bool
        """
        login_url = (
            f"{self.base_url}/admin/launch?script=rh&template=login&action=login"
        )

        login_data = urllib.parse.urlencode(
            {"f_user_id": self.username, "f_password": self.password}
        ).encode("utf-8")

        self.logger.debug("Logging in to %s", self.hostname)

        try:
            request = urllib.request.Request(
                login_url,
                data=login_data,
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            response = self.opener.open(request, timeout=REQUEST_TIMEOUT)

            # Check if we got redirected to home (successful login)
            if response.geturl() and "home" in response.geturl():
                self.logger.info("Login successful")
                return True

            # Also check for session cookie
            for cookie in self.cookie_jar:
                if cookie.name == "session":
                    self.logger.info("Login successful (session cookie obtained)")
                    return True

            self.logger.error("Login failed - no session cookie obtained")
            return False

        except Exception as e:  # pylint: disable=broad-exception-caught
            self.logger.error("Login error: %s", e)
            return False

    @staticmethod
    def reply_status(result):
        """
        Describe a failed reply for the log, without the rest of the reply
        :param result: dict returned by execute_command(), or None
        :return: str
        """
        return f"status {result.get('status')}" if result else "no usable reply"

    def execute_command(self, cmd, label=None):
        """
        Execute a command via JSON API
        :param cmd: Command string to execute
        :param label: Text to log in place of a command that must not be logged. The
            status message of the reply is then left out too, as it may repeat the command
        :return: dict with response or None on error
        """
        # Use json-login endpoint - PostRedirectHandler will preserve POST data on redirect
        api_url = f"{self.base_url}/admin/launch?script=rh&template=json-request&action=json-login"

        payload = json.dumps({"cmd": cmd}).encode("utf-8")

        self.logger.debug("Executing command: %s...", label or cmd[:100])

        try:
            request = urllib.request.Request(
                api_url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )

            response = self.opener.open(request, timeout=REQUEST_TIMEOUT)
            response_data = response.read().decode("utf-8")

            # Handle empty response
            if not response_data:
                self.logger.error("Empty response from server")
                return None

            result = json.loads(response_data)

            if result.get("status") == "OK":
                self.logger.debug(
                    "Command successful: %s", label or result.get("status_message", "")
                )
            else:
                self.logger.error(
                    "Command failed: %s",
                    label or result.get("status_message", "Unknown error"),
                )
                if label and result.get("status") != "ERROR":
                    return None
            return result

        except Exception as e:  # pylint: disable=broad-exception-caught
            self.logger.error("Command execution error: %s", label or e)
            return None

    def get_current_cert_info(self):
        """
        Get information about the current HTTPS certificate
        :return: dict with cert info or None
        """
        result = self.execute_command("show web")
        if not result or result.get("status") != "OK":
            return None

        data = result.get("data", [])
        for section in data:
            if section.get("header") == "Web User Interface":
                cert_name = section.get("HTTPS certificate name")
                return {
                    "cert_name": cert_name,
                    "https_enabled": section.get("HTTPS enabled") == "yes",
                }
        return None

    def get_cert_validity(self, cert_name):
        """
        Get certificate validity dates
        :param cert_name: Name of certificate
        :return: dict with validity info or None
        """
        result = self.execute_command("show crypto certificate")
        if not result or result.get("status") != "OK":
            return None

        # Accept bare names and the headings shown by the Onyx CLI. A substring
        # match could activate a different object such as "target-backup".
        label = f"Certificate with name '{cert_name}'"
        headings = (cert_name, label, f"{label} (default-cert)")
        for cert in result.get("data", []):
            for heading, fields in cert.items():
                if heading not in headings:
                    continue
                info = {k: v for item in fields for k, v in item.items()}
                if info.get("Validity"):
                    validity = info["Validity"][0]
                    return {
                        "starts": validity.get("Starts"),
                        "expires": validity.get("Expires"),
                        "key_status": info.get("Private Key"),
                    }
        return None

    def import_certificate(self, cert_name, cert_pem, key_pem):
        """
        Import a certificate and private key
        :param cert_name: Name for the certificate
        :param cert_pem: PEM-encoded certificate
        :param key_pem: PEM-encoded private key
        :return: bool
        """
        # Import public certificate
        self.logger.info("Importing public certificate as '%s'", cert_name)
        cert_cmd = f'crypto certificate name {cert_name} public-cert pem "{cert_pem}"'
        result = self.execute_command(cert_cmd)
        if not result or result.get("status") != "OK":
            self.logger.error(
                "Failed to import public certificate: %s", self.reply_status(result)
            )
            return False

        # Import private key
        self.logger.info("Importing private key for '%s'", cert_name)
        key_cmd = f'crypto certificate name {cert_name} private-key pem "{key_pem}"'
        result = self.execute_command(key_cmd, label="private key import")
        if not result or result.get("status") != "OK":
            self.logger.error(
                "Failed to import private key: %s", self.reply_status(result)
            )
            return False

        self.logger.info("Certificate and key imported successfully")
        return True

    def set_https_certificate(self, cert_name):
        """
        Set the certificate to use for HTTPS
        :param cert_name: Name of certificate to use
        :return: bool
        """
        self.logger.info("Setting HTTPS certificate to '%s'", cert_name)
        result = self.execute_command(f"web https certificate name {cert_name}")
        if not result or result.get("status") != "OK":
            self.logger.error(
                "Failed to set HTTPS certificate: %s", self.reply_status(result)
            )
            return False

        return True

    def delete_certificate(self, cert_name):
        """
        Delete a certificate
        :param cert_name: Name of certificate to delete
        :return: bool
        """
        self.logger.info("Deleting certificate '%s'", cert_name)
        result = self.execute_command(f"no crypto certificate name {cert_name}")
        if not result or result.get("status") != "OK":
            self.logger.error(
                "Failed to delete certificate: %s", self.reply_status(result)
            )
            return False
        return True

    def save_config(self):
        """
        Save configuration to persistent storage
        :return: bool
        """
        self.logger.info("Saving configuration")
        result = self.execute_command("write memory")
        if not result or result.get("status") != "OK":
            self.logger.error(
                "Failed to save configuration: %s", self.reply_status(result)
            )
            return False
        return True


def parse_cert_expiry(pem_file):
    """Parse certificate expiration date from PEM file"""
    try:
        from OpenSSL import crypto as c

        with open(pem_file, "rb") as fh:
            cert = c.load_certificate(c.FILETYPE_PEM, fh.read())
        return datetime.strptime(cert.get_notAfter().decode("utf8"), "%Y%m%d%H%M%SZ")
    except ImportError:
        # Fall back to openssl command if pyOpenSSL not available
        import subprocess

        result = subprocess.run(
            ["openssl", "x509", "-enddate", "-noout", "-in", pem_file],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            # Parse "notAfter=Nov 24 22:30:18 2026 GMT"
            date_str = result.stdout.strip().split("=")[1]
            return datetime.strptime(date_str, "%b %d %H:%M:%S %Y %Z")
    return None


def read_pem_file(filepath):
    """Read PEM file and return contents"""
    with open(filepath, encoding="utf-8") as f:
        return f.read().strip()


def sha256_fingerprint(text):
    """Read a SHA-256 fingerprint argument: 64 hex digits, colons and case ignored"""
    value = text.replace(":", "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", value):
        raise argparse.ArgumentTypeError(
            "must be a SHA-256 fingerprint of 64 hex digits, with or without colons"
        )
    return value


def pem_fingerprint(pem):
    """Return the SHA-256 fingerprint of the first certificate in a PEM text, or None"""
    block = re.search(
        r"-----BEGIN CERTIFICATE-----.+?-----END CERTIFICATE-----", pem, re.DOTALL
    )
    if not block:
        return None
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(block[0])).hexdigest()


def main():
    parser = argparse.ArgumentParser(
        description="Update NVIDIA Onyx switch SSL certificate via JSON API"
    )
    parser.add_argument(
        "--hostname", required=True, help="Onyx switch hostname or IP address"
    )
    parser.add_argument(
        "--username", required=True, help="Switch username with admin access"
    )
    parser.add_argument("--password", required=True, help="Switch password")
    parser.add_argument(
        "--cert-name",
        default="custom-cert",
        help="Name for the certificate on the switch (default: custom-cert)",
    )
    parser.add_argument(
        "--key-file", required=True, help="X.509 Private key filename (PEM format)"
    )
    parser.add_argument(
        "--cert-file", required=True, help="X.509 Certificate filename (PEM format)"
    )
    check = parser.add_mutually_exclusive_group()
    check.add_argument(
        "--fingerprint",
        type=sha256_fingerprint,
        metavar="HEX",
        help="SHA-256 fingerprint of the certificate the switch serves now, with or "
        "without colons. For the first deployment: it changes with every renewal",
    )
    check.add_argument(
        "--ca-file",
        metavar="PATH",
        help="PEM file with the CA to verify the switch's certificate against. "
        "--hostname must be a name in that certificate. For renewals",
    )
    check.add_argument(
        "--insecure",
        action="store_true",
        help="Do not check the switch's certificate. This is also what happens without "
        "any of the three options, but a later version will require one of them",
    )
    parser.add_argument(
        "--force-update",
        action="store_true",
        help="Force update even if certificate seems current",
    )
    parser.add_argument(
        "--no-save", action="store_true", help="Do not save configuration after update"
    )
    parser.add_argument(
        "--retry-save",
        action="store_true",
        help="Only save the running configuration, including all pending changes. "
        "Requires the requested HTTPS certificate to be active with matching expiry",
    )
    parser.add_argument("--quiet", action="store_true", help="Minimal output")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")

    args = parser.parse_args()
    if args.retry_save and (args.force_update or args.no_save):
        parser.error("--retry-save cannot be combined with --force-update or --no-save")

    # Validate files exist
    if not os.path.isfile(args.key_file):
        print(f"ERROR: --key-file '{args.key_file}' doesn't exist!")
        sys.exit(2)
    if not os.path.isfile(args.cert_file):
        print(f"ERROR: --cert-file '{args.cert_file}' doesn't exist!")
        sys.exit(2)

    if args.ca_file is not None and not os.path.isfile(args.ca_file):
        print(f"ERROR: --ca-file '{args.ca_file}' doesn't exist!")
        sys.exit(2)

    # The switch serves the new certificate as soon as it is set, so with --fingerprint
    # the connections after that step need the fingerprint of the new certificate
    new_fingerprint = None
    if args.fingerprint is not None:
        new_fingerprint = pem_fingerprint(read_pem_file(args.cert_file))
        if new_fingerprint is None:
            print(f"ERROR: --cert-file '{args.cert_file}' holds no PEM certificate!")
            sys.exit(2)

    # Create updater
    try:
        updater = OnyxCertUpdater(
            hostname=args.hostname,
            username=args.username,
            password=args.password,
            debug=args.debug,
            fingerprint=args.fingerprint,
            ca_file=args.ca_file,
        )
    except OSError as e:
        print(f"ERROR: Cannot use --ca-file '{args.ca_file}': {e}")
        sys.exit(2)

    # Logged, not printed, so that it also appears with --quiet
    if args.insecure:
        updater.logger.warning(
            "--insecure selected. The switch's certificate is not checked."
        )
    elif args.fingerprint is None and args.ca_file is None:
        updater.logger.warning(
            "The switch's certificate is not checked. A later version will require one of"
            " --fingerprint, --ca-file or --insecure"
        )

    # Login
    if not updater.login():
        print("ERROR: Login failed!")
        sys.exit(2)

    # Get current certificate info
    current_info = updater.get_current_cert_info()
    active_name = current_info.get("cert_name") if current_info else None
    if current_info and not args.quiet:
        print(f"Current HTTPS certificate: {active_name}")

    # Check if update is needed (compare expiry dates)
    new_expiry = parse_cert_expiry(args.cert_file)
    if new_expiry and not args.quiet:
        print(f"New certificate expires: {new_expiry}")

    # Import and activation may have completed in different runs.
    existing_validity = updater.get_cert_validity(args.cert_name)
    reuse = False
    if existing_validity and not args.force_update:
        existing_expiry_str = existing_validity.get("expires")
        if existing_expiry_str:
            existing_expiry = datetime.strptime(
                existing_expiry_str, "%Y/%m/%d %H:%M:%S"
            )
            reuse = existing_expiry == new_expiry

    if reuse and existing_validity["key_status"] not in (None, "present"):
        print(
            "ERROR: The switch did not confirm a private key for this certificate. "
            "Check the key and use --force-update to repeat the import."
        )
        sys.exit(2)

    if reuse and not active_name:
        print("ERROR: Could not confirm the active HTTPS certificate!")
        sys.exit(2)

    if args.retry_save:
        # write memory saves all running changes, even those unrelated to HTTPS.
        if not reuse or active_name != args.cert_name:
            print(
                "ERROR: --retry-save requires the requested certificate to be active "
                "with a matching expiry!"
            )
            sys.exit(2)
    elif reuse and active_name == args.cert_name:
        print(
            "HTTPS certificate already active (expiry dates match). "
            "Skipped configuration save. To persist this change, review all pending "
            "switch changes before using --retry-save."
        )
        sys.exit(0)
    elif not reuse:
        cert_pem = read_pem_file(args.cert_file)
        key_pem = read_pem_file(args.key_file)
        if existing_validity:
            if not args.quiet:
                print(f"Removing existing certificate '{args.cert_name}'")
            updater.delete_certificate(args.cert_name)

        if not updater.import_certificate(args.cert_name, cert_pem, key_pem):
            print(
                "ERROR: Failed to import certificate! Check the certificate and key. "
                "Use --force-update to replace an incomplete import."
            )
            sys.exit(2)

    if not args.retry_save:
        if not updater.set_https_certificate(args.cert_name):
            print(
                "ERROR: Failed to set HTTPS certificate! Check the active name. "
                "If already active, review all pending changes before using "
                "--retry-save. Use --force-update for an incomplete key import."
            )
            sys.exit(2)
        if new_fingerprint is not None:
            updater.fingerprints.add(new_fingerprint)

    # Save configuration
    if not args.no_save and not updater.save_config():
        print(
            "ERROR: Failed to save configuration! Review all pending switch changes "
            "before using --retry-save."
        )
        sys.exit(2)

    new_info = updater.get_current_cert_info()
    if not new_info or new_info.get("cert_name") != args.cert_name:
        print("ERROR: Could not confirm the active HTTPS certificate!")
        sys.exit(2)

    if not args.quiet:
        if args.retry_save:
            print("Configuration saved.")
        else:
            print("Certificate updated successfully!")
        print(f"HTTPS certificate is now: {new_info.get('cert_name')}")

    sys.exit(0)


if __name__ == "__main__":
    main()
