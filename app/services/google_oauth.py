import requests

from app.core.config import settings



def get_google_oauth_codes() -> dict:
	"""
	```
	{
		"device_code": str,
		"user_code": str,
	}
	```
	"""
	response = requests.post(
		"https://oauth2.googleapis.com/device/code",
		data={
			"client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
			"scope": "openid profile email https://www.googleapis.com/auth/youtube",
		},
	)
	return response.json()

def get_google_oauth_access_token(device_code: str) -> dict:
	"""
	```
	{
		"token_type": str,
		"access_token": str,
		"refresh_token": str,
	}
	```
	"""
	response = requests.post(
		"https://oauth2.googleapis.com/token",
		data={
			"client_id": settings.GOOGLE_OAUTH_CLIENT_ID,
			"client_secret": settings.GOOGLE_OAUTH_CLIENT_SECRET,
			"device_code": device_code,
			"grant_type": "urn:ietf:params:oauth:grant-type:device_code",
		},
	)
	return response.json()

def get_google_user_info(access_token: str) -> dict:
	"""
	```
	{
		"sub": str,
		"name": str,
		"given_name": str,
		"family_name": str,
		"picture": str,
		"email": str,
		"email_verified": bool
	}
	```
	"""
	response = requests.get(
		"https://www.googleapis.com/oauth2/v3/userinfo",
		headers={
			"Authorization": f"Bearer {access_token}"
		}
	)
	return response.json()

def get_google_user_subscriptions(access_token: str, count: int = 10) -> dict:
	"""
	```
	{
		"kind": str,
		"etag": str,
		"pageInfo": {
			"totalResults": int,
			"resultsPerPage": int
		},
		"items": [
			{
				"kind": str,
				"etag": str,
				"id": str,
				"snippet": {
					"publishedAt": str,
					"title": str,
					"description": str,
					"resourceId": {
						"kind": str,
						"channelId": str
					},
					"channelId": str,
					"thumbnails": {
						"default": {
							"url": str
						},
						"medium": {
							"url": str
						},
						"high": {
							"url": str
						}
					}
				}
			}
		]
	}
	```
	"""
	response = requests.get(
		f"https://www.googleapis.com/youtube/v3/subscriptions?part=snippet&mine=true&maxResults={count}",
		headers={
			"Authorization": f"Bearer {access_token}"
		}
	)
	return response.json()
