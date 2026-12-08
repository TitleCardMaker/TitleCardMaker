from base64 import b64encode
from datetime import datetime, timedelta
from io import BytesIO
from pathlib import Path
from random import choices as random_choices
from re import IGNORECASE
from re import compile as re_compile
from string import hexdigits
from typing import (
    Any,
    Literal,
    TypedDict,
    TypeVar,
    get_args,
    get_origin,
    overload,
)

import urllib3
from PIL import Image
from pydantic import BaseModel, ValidationError
from requests import (
    JSONDecodeError,
    ReadTimeout,
    RequestException,
    Response,
    Session,
    get,
)
from tenacity import retry, stop_after_attempt, wait_exponential, wait_fixed

from app.logging.logger import log


class CachedResult(TypedDict):
    expiration: datetime
    result: Any


class WebInterface:
    """
    This class defines a WebInterface, which is a type of interface that
    makes requests using some persistent session and returns JSON
    results. This object caches requests/results for better performance.
    """

    """Maximum time allowed for a single GET request"""
    REQUEST_TIMEOUT = 15

    """Directory for all temporary images created during image creation"""
    _TEMP_DIR = Path(__file__).parent / '.objects'

    """Regex to match URL's"""
    _URL_REGEX = re_compile(r'^((?:https?:\/\/)?.+)(?=\/)', IGNORECASE)

    """Content to ignore if returned by any GET request"""
    BAD_CONTENT = (
        b'<html><head><title>',
        b'<Code>AccessDenied</Code>',
        b'<!DOCTYPE html>',
        b'"errors"',
    )


    def __init__(self,
            name: str,
            verify_ssl: bool = True,
            *,
            cache: bool = True,
            cache_age: timedelta = timedelta(minutes=20),
        ) -> None:
        """
        Construct a new instance of a WebInterface. This creates creates
        cached request and results lists, and establishes a session for
        future use.

        Args:
            name: Name (for logging) of this interface.
            verify_ssl: Whether to verify SSL requests with this
                interface.
            cache: Whether to cache requests with this interface.
            cache_age: Maximum duration to cache an individual request
                (if enabled).
        """

        # Store name of this interface
        self.name = name

        # Create session for persistent requests
        self.session = Session()

        # Whether to verify SSL
        self.session.verify = verify_ssl
        if not self.session.verify:
            urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
            log.debug(f'Not verifying SSL connections for {name}')

        # Cache details
        self.__do_cache = cache
        # Cache maps URLS to dicts of string-params to results
        self.__cache: dict[str, dict[str, CachedResult]] = {}
        self.__max_cache_age = cache_age
        self.__last_request: datetime | None = None


    def __repr__(self) -> str:
        """Returns an unambiguous string representation of the object."""

        return f'<WebInterface to {self.name}>'


    @retry(stop=stop_after_attempt(5),
           wait=wait_fixed(5)+wait_exponential(min=1, max=16),
           before_sleep=lambda _:log.warning('Failed to submit GET request, retrying..'),
           reraise=True)
    def __retry_get(self, url: str, params: dict) -> Any:
        """
        Retry the given GET request until successful (or really fails).

        Args:
            url: The URL of the GET request.
            params: The params of the GET request.

        Returns:
            JSON return of the specified GET request.
        """

        return self.session.get(
            url=url,
            params=params,
            timeout=self.REQUEST_TIMEOUT
        ).json()


    def __clear_outdated_cache(self) -> None:
        """
        Clear the cache of all requests whose expiration has passed.
        """

        # Only need to evaluate cache if the last request was too long ago
        now = datetime.now()
        if (not self.__last_request
            or not self.__last_request + self.__max_cache_age < now):
            return None

        # Identify which elements need to be removed
        to_remove: list[tuple[str, str]] = []
        for url, sub in self.__cache.items():
            for params, expiration in sub.items():
                if expiration['expiration'] < now:
                    to_remove.append((url, params))

        # Remove elements from queries and results
        for url, params in to_remove:
            self.__cache.get(url, {}).pop(params, None)

        return None


    @staticmethod
    def get_image_size(url: str) -> tuple[int, int]:
        """
        Get the size of the image at the given URL.

        Args:
            url: URL of the image to get the dimensions of.

        Returns:
            Tuple of the image dimensions (width, height) in pixels.
            Values of (0, 0) are returned if the dimensions cannot be
            determined.
        """

        try:
            if (response := get(url, timeout=30)).ok and response.content:
                return Image.open(BytesIO(response.content)).size
            raise ValueError
        except Exception:  # noqa: BLE001
            log.exception('Unable to determine image dimensions')
            return 0, 0


    def get(self,
            url: str,
            params: dict | None = None,
            *,
            cache: bool = True,
        ) -> dict | Any:
        """
        Wrapper for getting the JSON return of the specified GET
        request. If the provided URL and parameters are identical to the
        previous request, then a cached result is returned instead (if
        enabled).

        Args:
            url: URL to pass to GET.
            Parameters to pass to GET.
            cache: Whether to utilized cached results for this request.

        Returns:
            Parsed JSON return of the specified GET request.
        """

        # If not caching, just query and return
        params = params or {}
        if not self.__do_cache or not cache:
            return self.__retry_get(url=url, params=params)

        # Look through all cached results for this exact URL+params; if
        # found, skip the request and return that result - if caching
        if cache:
            self.__clear_outdated_cache()
            result = self.__cache.get(url, {}).get(str(params), '_None')
            if result != '_None':
                return result['result']

        # Make new request
        result = self.__retry_get(url=url,params=params)
        self.__last_request = datetime.now()

        # Add to cache
        if url not in self.__cache:
            self.__cache[url] = {}
        self.__cache[url][str(params)] = {
            'result': result,
            'expiration': self.__last_request + self.__max_cache_age
        }

        # Return result
        return result


    @staticmethod
    def get_random_filename(base: Path, extension: str = 'webp') -> Path:
        """
        Get the path to a randomly named image.

        Args:
            base: Base image used for the randomized path.
            extension: Extension of randomized file to create.

        Returns:
            Path to the randomized file. This file LIKELY DOES NOT
            exist.
        """

        random_chars = ''.join(random_choices(hexdigits, k=8))

        return base.parent / f'{base.stem}.{random_chars}.{extension}'


    @staticmethod
    def download_image(image: str | bytes, destination: Path) -> bool:
        """
        Download the provided image to the destination filepath.

        Args:
            image: URL to the image to download, or bytes of the image
                to write.
            destination: Destination path to download the image to.

        Returns:
            Whether the image was successfully downloaded.
        """

        # Make parent folder structure
        destination.parent.mkdir(parents=True, exist_ok=True)

        # If content of image, just write directly to file
        if isinstance(image, bytes):
            if WebInterface.verify_image_content('content', image):
                destination.write_bytes(image)
                log.trace(f'Downloaded {len(image):,} bytes')
                return True
            return False

        # Attempt download
        url = image
        try:
            content = get(url, timeout=30).content
        except Exception:  # noqa: BLE001
            log.exception('Cannot download image, returned error')
            return False

        # Validate content
        if not WebInterface.verify_image_content(url, content):
            log.trace(content)
            return False

        # Write content to file
        destination.write_bytes(content)
        log.trace(f'Downloaded {len(content):,} bytes from {url}')
        return True


    @staticmethod
    def download_image_raw(image: str) -> bytes | None:
        """
        Download and return the provided image URL.

        Args:
            image: URL to the image to download.

        Returns:
            The bytes of the downloaded image. None if the image could
            not be downloaded.
        """

        # Download content
        url = image
        try:
            content = get(url, timeout=30).content
        except Exception: # pylint: disable=broad-except  # noqa: BLE001
            log.exception('Cannot download image, returned error')
            return None

        # Validate content
        if not WebInterface.verify_image_content(url, content):
            return None

        log.trace(f'Downloaded {len(content):,} bytes from {url}')
        return content


    @staticmethod
    def verify_image_content(url: str, content: bytes) -> bool:
        """
        Validate the content of the image which comes from the provided
        URL.

        Args:
            url: URL which corresponds to the given content.
            content: Raw content beng validated.

        Returns:
            True if the content is valid, False otherwise.
        """

        try:
            if not content:
                raise ValueError(f'URL {url} returned no content')
            if any(bc in content for bc in WebInterface.BAD_CONTENT):
                raise ValueError(f'URL {url} returned malformed content')
        except ValueError:
            log.exception('Cannot download image, returned error')
            return False

        return True


ModelType = TypeVar('ModelType', bound=BaseModel)


class WebSession:
    def __init__(self,
            base_url: str,
            *,
            verify_ssl: bool = True,
            base_parameters: dict[str, Any] | None = None,
            base_headers: dict[str, str] | None = None,
            timeout: int = 15,
        ) -> None:
        """
        Construct a new instance of a WebSession. This creates a new
        session for the given base URL, parameters, and headers.

        Args:
            base_url: Base URL to use for all requests.
            verify_ssl: Whether to verify SSL connections with this
                session.
            base_parameters: Base parameters to use for all requests.
            base_headers: Base headers to use for all requests.
            timeout: Timeout (in seconds) for all requests.
        """

        self.session = Session()
        self.session.verify = verify_ssl

        self._base_url = base_url.removesuffix('/')
        self._timeout = timeout
        self._base_parameters = base_parameters or {}
        self._base_headers = base_headers or {}


    def _request(self,
            method: Literal['GET', 'POST', 'PUT', 'DELETE'],
            endpoint: str,
            parameters: dict[str, Any] = {},
            data: Any | None = None,
            headers: dict[str, str] | None = None,
        ) -> Response:
        """
        Submit a request to the given endpoint with the given
        parameters.

        Args:
            method: Method to submit the request with.
            endpoint: Endpoint to submit the request to.
            parameters: Parameters to pass to the request. These will
                be merged with the base parameters for this session.
            data: Body of the request.
            headers: Headers to pass to the request. These will be
                merged with the base headers for this session.

        Returns:
            The response from the request.
        """

        return self.session.request(
            method,
            f'{self._base_url}/{endpoint.removeprefix("/")}',
            params=self._base_parameters | parameters,
            data=data,
            headers=self._base_headers | (headers or {}),
            timeout=self._timeout,
        )


    @overload
    def get(self,
            endpoint: str,
            *,
            parameters: dict[str, Any] = {},
            response_model: type[ModelType],
        ) -> ModelType | None: ...

    @overload
    def get(self,
            endpoint: str,
            *,
            parameters: dict[str, Any] = {},
            response_model: type[list[ModelType]],
        ) -> list[ModelType] | None: ...

    def get(self,
            endpoint: str,
            *,
            parameters: dict[str, Any] = {},
            response_model: (
                type[ModelType]
                | type[list[ModelType]]
                | None
            ) = None,
        ) -> ModelType | list[ModelType] | None:
        """
        Submit a GET request to the given endpoint with the given
        parameters.

        Args:
            endpoint: Endpoint to submit the GET request to.
            parameters: Parameters to pass to the GET request. These
                will be merged with the base parameters for this
                session.
            response_model: Model to validate the response against. If
                None, the response will be returned as a JSON object. If
                a list is provided, each item will be validated against
                the model.

        Returns:
            The validated response. None if the response could not be
            validated or if the response model was not provided.
        """

        try:
            response = self._request('GET', endpoint, parameters=parameters)
        except ReadTimeout:
            log.exception(
                f'Timeout while requesting {self._base_url}/{endpoint}'
            )
            return None

        if response_model is None:
            try:
                return response.json()
            except Exception:  # noqa: BLE001
                log.exception('Unable to parse response as JSON')
                log.trace(f'Response: {response.text}')
                return None

        # A 404 means the resource does not exist; the body is an error
        # object, not the requested model, so do not attempt to parse it
        if response.status_code == 404:
            log.debug(f'Resource not found: {response.url}')
            return None

        # If the response model was provided as a list - i.e. list[...]
        # then parse each item against the model
        if get_origin(response_model) in (list, list.__class__):
            submodel: ModelType = get_args(response_model)[0]
            try:
                return [
                    submodel.model_validate(item) for item in response.json()
                ]
            except (ValidationError, JSONDecodeError):
                log.exception(
                    'Unable to parse response as list of response models'
                )
                log.trace(f'Response: {response.text}')
                return None

        text = response.text
        try:
            return response_model.model_validate_json(text) # type: ignore
        except ValidationError:
            log.exception('Unable to parse response as JSON model')
            log.trace(f'URL: {response.url} - Response: {text}')
            try:
                return response_model.model_validate(response.json()) # type: ignore
            except (ValidationError, JSONDecodeError):
                log.exception('Unable to parse response as model')
                log.trace(f'URL: {response.url} - Response: {text}')
                return None

        return None


    def is_not_found(self,
            endpoint: str,
            *,
            parameters: dict[str, Any] = {},
        ) -> bool:
        """
        Determine whether a GET request to the given endpoint is
        answered with an HTTP 404.

        Args:
            endpoint: Endpoint to submit the GET request to.
            parameters: Parameters to pass to the GET request. These
                will be merged with the base parameters for this
                session.

        Returns:
            True only if the server explicitly responded with a 404.
            False for any other response, or if the request failed
            (e.g. timeout, connection error), as the resource's
            existence cannot be confirmed in those cases.
        """

        try:
            response = self._request('GET', endpoint, parameters=parameters)
        except RequestException:
            log.exception(
                f'Error while requesting {self._base_url}/{endpoint}'
            )
            return False

        return response.status_code == 404


    def get_raw(self,
            endpoint: str,
            *,
            parameters: dict[str, Any] = {},
        ) -> bytes | None:
        """
        Submit a GET request to the given endpoint with the given
        parameters, and return the raw response content.

        Args:
            endpoint: Endpoint to submit the GET request to.
            parameters: Parameters to pass to the GET request. These
                will be merged with the base parameters for this
                session.

        Returns:
            The raw response content. None if the response could not be
            returned as bytes.
        """

        response = self._request('GET', endpoint, parameters=parameters)

        if response.ok and isinstance(response.content, bytes):
            return response.content

        return None


    def post_base64_image(self,
            endpoint: str,
            image: bytes,
            *,
            parameters: dict[str, Any] = {},
            headers: dict[str, str] = {'Content-Type': 'image/jpeg'},
        ) -> None:
        """
        Submit a POST request to the given endpoint with the given
        parameters, and the given image as a Base64 encoded string.

        Args:
            endpoint: Endpoint to submit the POST request to.
            image: The image to submit as a Base64 encoded string.
            parameters: Parameters to pass to the POST request. These
                will be merged with the base parameters for this session.
            headers: Headers to pass to the POST request.
        """

        _ = self._request(
            'POST',
            endpoint,
            parameters=parameters,
            data=b64encode(image),
            headers=headers,
        )


    def delete(
        self,
        endpoint: str,
        *,
        parameters: dict[str, Any] = {}
    ) -> None:
        """
        Submit a DELETE request to the given endpoint with the given
        parameters.

        Args:
            endpoint: Endpoint to submit the DELETE request to.
            parameters: Parameters to pass to the DELETE request. These
                will be merged with the base parameters for this session.
        """

        self._request('DELETE', endpoint, parameters=parameters)
