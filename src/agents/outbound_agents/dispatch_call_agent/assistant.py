import asyncio
import json
import os
import re
import uuid
from src.services.livekit_service import start_room_egress, stop_room_egress
from typing import AsyncIterable, Any
from typing import Dict, Optional, Union, Tuple

from livekit import rtc, api
from livekit.agents import Agent, llm, ModelSettings, FunctionTool, function_tool, get_job_context, RunContext
from openai import OpenAI

from src.agents.tools import get_load_by_reference, get_loads_by_city, get_carrier_details_by_mcnumber, \
	load_booking_interaction, post_load_booking, fetch_offer_by_id, fetch_load_by_id
from src.utils.load_summary_utils import generate_load_summary
from src.utils.logging import get_logger
from src.utils.redis_rag_utils import search_loads_in_redis


class OutboundCaller(Agent):
	def __init__(
			self,
			*,
			name: str,
			appointment_time: str,
			dial_info: dict[str, Any],
	):
		self.logger = get_logger()
		self.context_data = ""
		with open('src/agents/outbound_agents/dispatch_call_agent/dispatch_call_prompt.txt', 'r', encoding="utf-8") as file:
			self.response_prompt = file.read()

		self.dispatch_call_prompt = "Waiting for dispatch…"
		# self.instructions = self.dispatch_call_prompt  # update after init

		super().__init__(instructions=self.dispatch_call_prompt)

		# keep reference to the participant for transfers
		self.participant: rtc.RemoteParticipant | None = None
		self.dial_info = dial_info

	def set_participant(self, participant: rtc.RemoteParticipant):
		self.participant = participant

	async def hangup(self):
		"""Helper function to hang up the call by deleting the room"""
		job_ctx = get_job_context()
		await job_ctx.api.room.delete_room(
			api.DeleteRoomRequest(
				room=job_ctx.room.name,
			)
		)

	async def prepare_dispatch(self):
		"""
		Call this *every time a dispatch is received*.
		Fetches async data on the running loop and refreshes the prompt/instructions.
		"""
		load_uuid = self.dial_info["load_id"]

		# fetch both concurrently on the existing event loop
		load_dto, offer_dto = await asyncio.gather(
			fetch_load_by_id(load_uuid),
			fetch_offer_by_id(load_uuid),
		)

		# build summary (sync)
		self.load_summary = generate_load_summary(load_dto=load_dto, offer_dto=offer_dto)
		self.logger.info(f"Load Summary {self.load_summary}")

		# rebuild the full instruction block
		self.dispatch_call_prompt = (
			f"user_input : {self.context_data}\n"
			f"Prompt: {self.response_prompt}\n"
			f"Load Summary: {self.load_summary}"
		)

		# update instructions for this run (LiveKit Agents lets you assign)
		# self.instructions = self.dispatch_call_prompt
		# If your SDK has a context helper: await ctx.update_instructions(self.dispatch_call_prompt)

	@function_tool()
	async def end_call(self, ctx: RunContext):
		"""Called when the user wants to end the call"""
		self.logger.info(f"Ending the call for {self.participant.identity}")

		# --- Stop egress if running ---
		job_ctx = get_job_context()
		egress_id = None
		try:
			if hasattr(job_ctx, "state") and isinstance(job_ctx.state, dict):
				egress_id = job_ctx.state.get("egress_id")
			if egress_id:
				success = await stop_room_egress(egress_id)
				if success:
					self.logger.info(f"Stopped egress recording. egress_id={egress_id}")
				else:
					self.logger.error(f"Failed to stop egress recording. egress_id={egress_id}")
		except Exception as e:
			self.logger.error(f"Error while stopping egress: {e}")
		# -------------------------------

		await ctx.session.say("Thanks for confirming everything. Have a great day!")
		# :white_check_mark: Hang up after the goodbye
		await self.hangup()

	async def llm_node(
			self,
			chat_ctx: llm.ChatContext,
			tools: list[FunctionTool],
			model_settings: ModelSettings
		) -> AsyncIterable[llm.ChatChunk]:

		logger = get_logger()

		# --- start recording at beginning of conversation ---
		ctx = get_job_context()
		if not hasattr(self, "_egress_started"):
			self._egress_started = True
			session_id = str(uuid.uuid4())
			egress_id = await start_room_egress(ctx, session_id)
			if egress_id:
				logger.info(f"Recording started. Egress ID: {egress_id}")
				ctx.state["egress_id"] = egress_id
			else:
				logger.error("Failed to start recording")
		# ----------------------------------------------------

		user_input = chat_ctx._items[-1].content
		self.context_data = user_input

		if getattr(self, "dispatch_call_prompt", None):
			chat_ctx.add_message(role="system", content=self.dispatch_call_prompt)

		async for chunk in Agent.default.llm_node(self, chat_ctx, tools, model_settings):
			yield chunk
