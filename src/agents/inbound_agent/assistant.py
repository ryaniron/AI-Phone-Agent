import asyncio
import json
import os
import re
import uuid
from typing import AsyncIterable, Any
from typing import Dict, Optional, Union, Tuple

from livekit import rtc, api
from livekit.agents import Agent, llm, ModelSettings, FunctionTool, function_tool, get_job_context, RunContext
from openai import OpenAI
from langdetect import detect
import cartesia
from assistant import detect_language, voice_map, tts_generate, livekit_send_audio


from src.agents.tools import get_load_by_reference, get_loads_by_city, get_carrier_details_by_mcnumber, \
	load_booking_interaction, post_load_booking, fetch_offer_by_id, fetch_load_by_id
from src.utils.load_summary_utils import generate_load_summary
from src.utils.logging import get_logger
from src.utils.redis_rag_utils import search_loads_in_redis
from config.settings import get_env_variable

class Assistant(Agent):
	def __init__(self):
		super().__init__(
			instructions="You are an assistant for a logistics brokerage. Handle user queries related to load searches and load details.")
		self.logger = get_logger()
		self.intents = ["search_carrier", "search_loads", "load_details", "rate_agreed", "book_load", "unknown"]
		self.intent_to_tool = {
			"search_carrier": "get_carrier_details",
			"search_loads": "get_loads_by_city",
			"load_details": "get_load_by_reference",
			"offer_price": "offer_price_and_max",
			"rate_agreed": "load_booking_interaction",
			"book_load": "post_load_booking",
			"price_negotiation": "price_negotiation"
		}
		self.client = OpenAI(api_key=get_env_variable("OPENAI_API_KEY", section="default"))
		self.context_data = {}
		self.ctx = get_job_context()
		self.context_data["caller_phone_number"] = self.ctx.api.sip.phoneNumber
		self.context_data["agent_phone_number"] = self.ctx.api.sip.trunkPhoneNumber
		with open('src/agents/inbound_agent/response_prompt.txt', 'r') as file:
			self.response_prompt = file.read()

	async def handle_text_query(self, input_text: str) -> Dict[str, Union[str, dict]]:
		"""
		Handle incoming text queries and route to appropriate intent handler using LLM.
		Expects LLM instance to be passed from the session.
		"""
		intent, params = await self._detect_intent(input_text)
		self.logger.info(f"handle_text_query result: {{'intent': {intent}, 'parameters': {params}}}")
		return await self._route_intent(intent, params)

	async def _detect_intent(self, input_text: str) -> Tuple[str, Dict[str, Optional[str]]]:
		"""
		Detect the intent from user input using OpenAI LLM and extract relevant parameters.
		Falls back to regex if LLM is unavailable or fails.
		Returns a tuple of (intent, parameters).
		"""
		self.logger.info(f"Processing input for intent detection: {input_text}")
		user_input = input_text.lower().strip()
		params = {}

		# Define the prompt for LLM intent detection
		if self.client:
			with open('src/agents/inbound_agent/intent_prompt.txt', 'r') as file:
				self.intent_prompt = file.read()
			prompt = f"""Stored Context: {self.context_data}""" + self.intent_prompt
			messages = [
				{"role": "system", "content": prompt}
			]
			# Step 3: Add full history from chat_ctx if available (optional fallback-safe approach)
			if hasattr(self, "chat_ctx") and hasattr(self.chat_ctx, "_items"):
				for item in self.chat_ctx._items:
					if hasattr(item, "role") and hasattr(item, "content"):
						content_str = str(item.content) if not isinstance(item.content, str) else item.content
						messages.append({"role": item.role, "content": content_str})
			messages.append({"role": "user", "content": user_input})
			try:
				response = self.client.chat.completions.create(model="gpt-4.1", messages=messages)
				result = json.loads(response.choices[0].message.content)
				self.logger.debug(f"LLM intent detection result: {result}")

				intent = result.get("intent", "unknown")
				params = result.get("parameters", {})

				if intent != "unknown":
					return intent, params
				self.logger.info("LLM returned unknown intent, falling back to regex")
			except Exception as e:
				self.logger.error(f"Error in LLM intent detection: {str(e)}")
				self.logger.info("Falling back to regex due to LLM error")

		# Regex fallback for intent detection
		city_pattern = r'(?:loads?\s*(?:from|in)\s+([\w\s]+?))(?:\s*(?:to|destination)\s+([\w\s]+))?$'
		ref_pattern = r'(?:reference\s*number|load|track\s*load)\s*(\d+)'
		carrier_pattern = r'(?:carrier|mc\s*number)\s*(\d+)'
		rate_pattern = r'(?:rate\s*agreed|agree\s*to)\s*\$?(\d+)\s*(?:for\s*load|load)\s*(\d+)'
		book_pattern = r'(?:book\s*load|confirm\s*booking)\s*(\d+)'

		carrier_match = re.search(carrier_pattern, user_input)
		if carrier_match:
			params['mc_number'] = carrier_match.group(1)
			return "search_carrier", params

		city_match = re.search(city_pattern, user_input)
		if city_match:
			params['origin'] = city_match.group(1).strip()
			params['destination'] = city_match.group(2).strip() if city_match.group(2) else None
			if self.context_data.get("mc_number") is None:
				self.logger.info("Redirecting to search_carrier due to missing mc_number")
				return "search_carrier", {}
			return "search_loads", params

		ref_match = re.search(ref_pattern, user_input)
		if ref_match:
			params['reference_number'] = ref_match.group(1)
			if self.context_data.get("mc_number") is None:
				self.logger.info("Redirecting to search_carrier due to missing mc_number")
				return "search_carrier", {}
			return "load_details", params

		rate_match = re.search(rate_pattern, user_input)
		if rate_match:
			params['agreed_rate'] = int(rate_match.group(1))
			params['reference_number'] = rate_match.group(2)
			if self.context_data.get("mc_number") is None:
				self.logger.info("Redirecting to search_carrier due to missing mc_number")
				return "search_carrier", {}
			params = self._merge_context_params(params, self.context_data,
												["transaction_id", "carrier_id", "carrier_name", "mc_number",
												 "load_uuid", "transaction_status", "transaction_summary"])
			return "rate_agreed", params

		book_match = re.search(book_pattern, user_input)
		if book_match:
			params['reference_number'] = book_match.group(1)
			if self.context_data.get("mc_number") is None:
				return "search_carrier", {}
			params = self._merge_context_params(params, self.context_data,
												["load_uuid", "transaction_id", "carrier_id", "carrier_name",
												 "mc_number", "carrier_status", "agreed_rate"])
			return "book_load", params

		return "unknown", {}

	def _merge_context_params(self, params: Dict[str, Optional[Union[str, int]]], context: Dict, required_keys: list) -> \
	Dict[str, Optional[Union[str, int]]]:
		"""
		Merge parameters from context into params, ensuring required keys are populated.
		"""
		merged_params = params.copy()
		for key in required_keys:
			if key not in merged_params or merged_params[key] is None:
				merged_params[key] = context.get(key)
		return merged_params

	def detect_language(text: str) -> str: 
		"""Detect the language code of the given text."""
		try:
			lang_code = detect(text)  # returns 'en', 'es', 'pa', etc.
			return lang_code
		except:
			return "en"  # default to English
	
	def voice_map(lang_code: str) -> str:
		"""Map a language code to a Cartesia Sonic voice."""
		mapping = {
			"en": "sonic_en_male",
			"es": "sonic_es_female",
			"pa": "sonic_pa_male",
		}
		return mapping.get(lang_code, "sonic_en_male")

	async def tts_generate(text: str, voice: str) -> bytes:
		"""Generate TTS audio bytes using Cartesia Sonic for the given voice."""
		audio_bytes = await cartesia.sonic.generate(
			text=text,
			voice=voice,
			format="wav"
		)
		return audio_bytes


	async def livekit_send_audio(participant, audio_bytes: bytes):
		"""Send generated audio bytes to a LiveKit participant."""
		await participant.send_audio(audio_bytes)

	async def respond_to_driver(driver_input: str, participant):
		# 1. Detect language
		lang = detect_language(driver_input)

		# 2. Choose voice
		voice = voice_map(lang)

		# 3. Generate TTS
		response_text = "Hello, how can I help you today?"  # could be dynamic
		audio_bytes = await tts_generate(response_text, voice)

		# 4. Send to LiveKit
		await livekit_send_audio(participant, audio_bytes)


	async def _route_intent(self, intent: str, params: Dict[str, Optional[str]]) -> Dict[str, Union[str, dict]]:
		"""
		Route the detected intent to the appropriate handler and handle pending intents.
		"""
		self.logger.info(f"Routing intent: {intent} with params: {params}")
		if intent == "search_carrier":
			carrier = await self._handle_carrier_search(params.get('mc_number'))
			if "error" not in carrier and carrier.get("compliance") == "PASS":
				self.context_data["mc_number"] = params.get("mc_number")
				self.context_data["carrier_id"] = carrier.get("carrier_id")
				self.context_data["carrier_name"] = carrier.get("carrier_name")
				if carrier.get("compliance") == "PASS" and self.context_data["load_intent"] and self.context_data[
					"load_parameters"]:
					params = self.context_data["load_parameters"]
					load = await self._handle_load_search(params.get('origin'), params.get('destination'))
					return {"intent": "search_loads", "params": params, "api_response": load}
			return {"intent": intent, "params": params, "api_response": carrier}
		elif intent == "search_loads":
			self.context_data["load_params"] = params
			if 'mc_number' not in self.context_data:
				self.context_data["load_intent"] = intent
				self.context_data["load_parameters"] = params
				self.logger.info(
					f"Redirecting to search_carrier due to missing mc_number, storing pending intent: {intent}, params: {params}")
				return {"intent": "search_carrier", "params": {},
						"api_response": {"error": "Please provide your MC number to proceed with the load search."}}
			load = await self._handle_load_search(params.get('origin'), params.get('destination'))
			return {"intent": intent, "params": params, "api_response": load}
		elif intent == "load_details":
			if 'mc_number' not in self.context_data:
				self.context_data["pending_intent"] = intent
				self.context_data["pending_parameters"] = params
				self.logger.info(
					f"Redirecting to search_carrier due to missing mc_number, storing pending intent: {intent}, params: {params}")
				return {"intent": "search_carrier", "params": {},
						"api_response": {"error": "Please provide your MC number to access load details."}}
			load = await self._handle_load_details(params.get('reference_number'))
			return {"intent": intent, "params": params, "api_response": load}
		elif intent == "offer_price":
			return {"intent": intent, "params": params, "api_response": {"offer_price": self.context_data['offerPrice'],
																		 "offer_price_max": self.context_data[
																			 'offerPriceMax']}}
		elif intent == "price_negotiation":
			return {"intent": intent, "params": params, "api_response": {
				"negotiate": f"increase {params.get('previous_rate')} by 25% if it is less than or equal to {params.get('offerPriceMax')}"}}
		elif intent == "rate_agreed":
			if 'mc_number' not in self.context_data:
				self.context_data["pending_intent"] = intent
				self.context_data["pending_parameters"] = params
				self.logger.info(
					f"Redirecting to search_carrier due to missing mc_number, storing pending intent: {intent}, params: {params}")
				return {"intent": "search_carrier", "params": {},
						"api_response": {"error": "Please provide your MC number to proceed with rate agreement."}}
			params = self._merge_context_params(params, self.context_data,
												["transaction_id", "carrier_id", "carrier_name", "mc_number",
												 "load_uuid", "agreed_rate", "transaction_status",
												 "transaction_summary"])
			result = await self._handle_load_booking_interactions(
				params.get('transaction_id'), params.get('carrier_id'), params.get('carrier_name'),
				params.get('mc_number'), params.get('load_uuid'), params.get('agreed_rate'),
				params.get('transaction_status'), params.get('transaction_summary')
			)
			return {"intent": intent, "parameters": params, "api_response": result}
		elif intent == "book_load":
			if 'mc_number' not in self.context_data:
				self.context_data["pending_intent"] = intent
				self.context_data["pending_parameters"] = params
				self.logger.info(
					f"Redirecting to search_carrier due to missing mc_number, storing pending intent: {intent}, params: {params}")
				return {"intent": "search_carrier", "params": {},
						"api_response": {"error": "Please provide your MC number to book the load."}}
			params = self._merge_context_params(params, self.context_data,
												["load_uuid", "transaction_id", "carrier_id", "carrier_name",
												 "mc_number", "carrier_status", "agreed_rate"])
			result = await self._handle_post_load_booking(
				params.get('load_uuid'), params.get('transaction_id'), params.get('carrier_id'),
				params.get('carrier_name'), params.get('mc_number'), params.get('carrier_status'),
				params.get('agreed_rate')
			)
			return {"intent": intent, "parameters": params, "api_response": result}
		else:
			return {
				"error": "I'm sorry, I couldn't understand your request. Could you specify a city/state for load searches or a reference number for load details?"
			}

	async def _handle_carrier_search(self, mc_number: Optional[str]) -> Dict[str, Union[str, dict]]:
		"""
		Handle carrier details check using MC number.
		"""
		if not mc_number:
			self.logger.error("No mc_number provided")
			return {"error": "Please provide an MC number."}

		try:
			result = await get_carrier_details_by_mcnumber(mc_number)
			self.context_data[mc_number] = mc_number
			if not result:
				self.logger.info(f"No carrier found with MC number {mc_number}")
				return {"error": f"No carrier found with MC number {mc_number}."}
			self.logger.info(f"Carrier details retrieved: {result}")
			compliance = result.get("compliance")
			if compliance == "PASS":
				return result
			else:
				return {
					"error": f"Sorry, the carrier with MC number {mc_number} does not meet HWY HAUL compliance requirements."}
		except Exception as e:
			self.logger.error(f"Error retrieving carrier details: {str(e)}")
			return {"error": f"Error retrieving carrier details: {str(e)}"}

	async def _handle_load_search(self, origin: Optional[str], destination: Optional[str]) -> Dict[
		str, Union[str, dict]]:
		"""
		Handle load search queries by city or state.
		"""
		if not origin:
			self.logger.error("No origin provided for load search")
			return {"error": "Please provide at least an origin city or state."}

		try:
			redis_results = search_loads_in_redis(origin, destination)
			if redis_results:
				self.logger.info(f"Found {len(redis_results)} loads in Redis")
				return {"loads": redis_results}

			self.logger.info(f"No Redis loads found from {origin}" + (f" to {destination}" if destination else ""))

			# Optional fallback to API
			result = await get_loads_by_city(origin, destination)
			if not result:
				self.logger.info(f"No loads found from {origin}" + (f" to {destination}" if destination else ""))
				return {
					"error": f"No loads found from {origin}" + (f" to {destination}" if destination else "")
				}
			self.logger.info(f"Load search successful: {result}")
			return result
		except Exception as e:
			self.logger.error(f"Error searching for loads: {str(e)}")
			return {"error": f"Error searching for loads: {str(e)}"}

	async def _handle_load_details(self, reference_number: Optional[str]) -> Dict[str, Union[str, dict]]:
		"""
		Handle load details queries by reference number.
		"""
		if not reference_number:
			self.logger.error("No reference number provided for load details")
			return {"error": "Please provide a reference number."}

		try:
			result = await get_load_by_reference(reference_number)
			if not result:
				self.logger.info(f"No load found with reference number {reference_number}")
				return {"error": f"No load found with reference number {reference_number}."}
			self.logger.info(f"Load details retrieved: {result}")
			return result
		except Exception as e:
			self.logger.error(f"Error retrieving load details: {str(e)}")
			return {"error": f"Error retrieving load details: {str(e)}"}

	async def _handle_load_booking_interactions(self, transaction_id: str, carrier_id: str, carrier_name: str,
												mc_number: str, load_uuid: str, agreed_rate: int,
												transaction_status: str, transaction_summary: str):
		"""
		Handle posting load booking interaction after agreeing upon a rate.
		"""
		try:
			result = await load_booking_interaction(transaction_id, carrier_id, carrier_name, mc_number, load_uuid,
													agreed_rate, transaction_status, transaction_summary)
			if not result:
				self.logger.info(f"Failed posting the booking interaction for transaction id {transaction_id} {result}")
				return {"error": f"Failed posting booking interaction."}
			self.logger.info(f"Load booking interaction successful: {result}")
			return result
		except Exception as e:
			self.logger.error(f"Error posting load booking interaction: {str(e)}")
			return {"error": f"Error posting load booking interaction: {str(e)}"}

	async def _handle_post_load_booking(self, load_uuid: str, transaction_id: str, carrier_id: str, carrier_name: str,
										mc_number: str, carrier_status: str, agreed_rate: int):
		"""
		Handle posting load booking after posting booking interaction.
		"""
		try:
			result = await post_load_booking(load_uuid, transaction_id, carrier_id, carrier_name, mc_number,
											 carrier_status, agreed_rate)
			if not result:
				self.logger.info(
					f"Failed posting the load booking for transaction id {transaction_id} and load uuid {load_uuid}")
				return {"error": f"Failed posting booking."}
			self.logger.info(f"Load booking successful: {result}")
			return result
		except Exception as e:
			self.logger.error(f"Error posting load booking: {str(e)}")
			return {"error": f"Error posting load booking: {str(e)}"}

	async def llm_node(
			self,
			chat_ctx: llm.ChatContext,
			tools: list[FunctionTool],
			model_settings: ModelSettings
	) -> AsyncIterable[llm.ChatChunk]:
		logger = get_logger()

		# Debugging: Log ChatContext attributes to confirm structure
		logger.info(f"ChatContext attributes: {dir(chat_ctx)}")
		logger.info(f"ChatContext content: {vars(chat_ctx)}")

		# Preprocessing: Extract user input from chat_ctx.chatitems
		user_input = ""
		try:
			if hasattr(chat_ctx, "_items") and isinstance(chat_ctx._items, list) and chat_ctx._items:
				if hasattr(chat_ctx._items[-1], "content"):
					user_input = chat_ctx._items[-1].content
				else:
					logger.error("Last item in chat_ctx.chatitems has no content attribute")
					yield llm.ChatChunk(content="I'm sorry, I didn't receive a valid input.")
					return
			else:
				logger.error("chat_ctx has no chatitems attribute or chatitems list is empty")
				yield llm.ChatChunk(content="I'm sorry, I didn't receive any input.")
				return
		except Exception as e:
			logger.error(f"Error accessing user input from chat_ctx.chatitems: {str(e)}")
			yield llm.ChatChunk(content="I'm sorry, something went wrong with processing your input.")
			return

		logger.info(f"Extracted user input: {user_input}")
		# Step 1: Intent detection and entity extraction using handle_text_query
		try:
			intent_result = await self.handle_text_query(input_text=str(user_input))
			logger.info(f"Intent detection result: {intent_result}")
			intent = intent_result.get("intent", "unknown")
			entities = intent_result.get("parameters", {})
			api_response = intent_result.get("api_response", {})

			# Generate a conversational response inspired by the response prompt
			# response_content = self._generate_response(intent, entities, api_response)
			logger.info(f"api_response {json.dumps(api_response)}")
			chat_ctx.add_message(role="user",
								 content=f"Intent: {intent}, Entities: {json.dumps(entities)}, API Response: {json.dumps(api_response)}")
			chat_ctx.add_message(role="system", content=self.response_prompt)
		except Exception as e:
			logger.error(f"Error in handle_text_query: {str(e)}")
			yield llm.ChatChunk(id=str(uuid.uuid4()),
								content="I'm sorry, something went wrong during intent detection.")
			return

		# Update context_data
		self.context_data["intent"] = intent
		self.context_data["entities"] = entities
		self.context_data["response"] = api_response
		if intent == "search_carrier" and "error" not in api_response and api_response is not {}:
			self.context_data["carrier_id"] = api_response.get("carrier_id")
			self.context_data["carrier_name"] = api_response.get("carrier_name")
			self.context_data["carrier_status"] = "Registered"
		elif intent in ["search_loads", "load_details"] and "error" not in api_response:
			self.context_data["load_uuid"] = api_response.get("matched_load", {}).get("id") or api_response.get("id")
			self.context_data["offerPrice"] = api_response.get("matched_load", {}).get("offer", {}).get("data", {}).get(
				"offerPrice") or api_response.get("offer", {}).get("data", {}).get("offerPrice")
			self.context_data["offerPriceMax"] = api_response.get("matched_load", {}).get("offer", {}).get("data",
																										   {}).get(
				"offerPriceMax") or api_response.get("offer", {}).get("data", {}).get("offerPriceMax")
		elif intent == "rate_agreed" and "error" not in api_response:
			self.context_data["agreed_rate"] = entities.get("agreed_rate")
			self.context_data["transaction_status"] = entities.get("transaction_status")
			self.context_data["transaction_summary"] = entities.get("transaction_summary")
		elif intent == "book_load" and "error" not in api_response:
			self.context_data["carrier_status"] = "Registered"

		# Pass to default llm_node for further processing
		async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
			yield chunk
		# if intent == "search_carrier" and "error" not in api_response:
		#    if "load_params" in self.context_data:
		#        await self.handle_text_query("search loads")

	def _generate_response(self, intent: str, entities: Dict[str, Optional[str]],
						   api_response: Dict[str, Union[str, dict]]) -> str:
		"""
		Generate a conversational response based on intent, entities, and API response, sanitizing for TTS compatibility.
		"""
		# Generate the initial response
		if "error" in api_response:
			response = api_response["error"]
		elif intent == "search_carrier":
			response = f"I've verified your carrier details for MC number {entities.get('mc_number')}. How can I assist you further?"
		elif intent == "search_loads":
			matched_load = api_response.get("matched_load", {})
			if matched_load:
				response = (f"I found a load from {matched_load.get('origAddress', {}).get('city')} "
							f"{matched_load.get('origAddress', {}).get('state')} to "
							f"{matched_load.get('destAddress', {}).get('city')} "
							f"{matched_load.get('destAddress', {}).get('state')}. "
							f"Load Number: {matched_load.get('loadNumber')}, Equipment: {matched_load.get('equipment')}, "
							f"Pickup: {matched_load.get('earliestPickupDateTime')}, "
							f"Dropoff: {matched_load.get('earliestDropoffDateTime')}. "
							f"Let me know if you'd like more details!")
			else:
				origin = entities.get('origin')
				destination = entities.get('destination', '')
				response = (f"Sorry, I couldn't find any loads from {origin}" +
							(f" to {destination}" if destination else "") +
							". Could you try a different city or state?")
		elif intent == "load_details":
			if api_response.get("id"):
				response = (f"Here's the info for load reference number {entities.get('reference_number')}: "
							f"Origin: {api_response.get('origAddress', {}).get('city')} "
							f"{api_response.get('origAddress', {}).get('state')}, "
							f"Destination: {api_response.get('destAddress', {}).get('city')} "
							f"{api_response.get('destAddress', {}).get('state')}, "
							f"Equipment: {api_response.get('equipment')}, "
							f"Pickup: {api_response.get('earliestPickupDateTime')}, "
							f"Dropoff: {api_response.get('earliestDropoffDateTime')}. "
							f"Anything else I can help with?")
			else:
				response = f"Sorry, I couldn't find a load with reference number {entities.get('reference_number')}. Please check the number or let me know how else I can assist."
		elif intent == "rate_agreed":
			response = (
				f"Got it, the rate of ${entities.get('agreed_rate')} for load {entities.get('reference_number')} has been agreed upon. "
				f"Transaction summary: {entities.get('transaction_summary')}. "
				f"Would you like to proceed with booking this load?")
		elif intent == "book_load":
			response = (f"Load {entities.get('reference_number')} has been successfully booked! "
						f"Please confirm the details or let me know if there's anything else you need.")
		else:
			response = "I'm here to help with load searches or details. Could you specify a city/state for load searches or a reference number for load details?"

		# Sanitize the response to remove asterisks and other markdown symbols
		sanitized_response = re.sub(r'[\*_\`]+', '', response)
		if sanitized_response != response:
			self.logger.info(
				f"Sanitized response by removing markdown: Original='{response}', Sanitized='{sanitized_response}'")

		return sanitized_response
