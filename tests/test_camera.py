"""Tests for camera platform."""

import asyncio
from copy import deepcopy
import json
from pathlib import Path

import pytest
import respx
import httpx
from homeassistant.core import HomeAssistant
from homeassistant.const import STATE_IDLE
from homeassistant.components.camera.helper import get_camera_from_entity_id
from homeassistant.components.camera import Camera, DOMAIN as CAMERA_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from homeassistant.util import slugify
from custom_components.hikvision_next.hikvision_device import HikvisionDevice
from custom_components.hikvision_next.isapi import ISAPIClient
from pytest_homeassistant_custom_component.common import MockConfigEntry
from tests.conftest import load_fixture
from tests.conftest import TEST_CONFIG, TEST_HOST, mock_device_endpoints
import homeassistant.helpers.entity_registry as er


@pytest.mark.parametrize("init_integration", ["DS-7608NXI-I2"], indirect=True)
async def test_camera(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test camera initialization."""

    assert len(hass.states.async_entity_ids(CAMERA_DOMAIN)) == 3

    entity_id = "camera.ds_7608nxi_i0_0p_s0000000000ccrrj00000000wcvu_101"
    assert hass.states.get(entity_id)

    camera_entity = get_camera_from_entity_id(hass, entity_id)
    assert camera_entity.state == STATE_IDLE
    assert camera_entity.name == "garden"

    stream_url = await camera_entity.stream_source()
    assert stream_url == "rtsp://u1:%2A%2A%2A@1.0.0.255:10554/Streaming/channels/101"

    entity_registry = er.async_get(hass)
    entity_id = "camera.ds_7608nxi_i0_0p_s0000000000ccrrj00000000wcvu_102"
    camera_entity = entity_registry.async_get(entity_id)
    assert camera_entity.disabled
    assert camera_entity.original_name == "Sub-Stream"

    entity_id = "camera.ds_7608nxi_i0_0p_s0000000000ccrrj00000000wcvu_104"
    camera_entity = entity_registry.async_get(entity_id)
    assert camera_entity.disabled
    assert camera_entity.original_name == "Transcoded Stream"


@respx.mock
@pytest.mark.parametrize("init_integration", ["DS-7608NXI-I2"], indirect=True)
async def test_camera_snapshot(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test camera snapshot."""

    entity_id = "camera.ds_7608nxi_i0_0p_s0000000000ccrrj00000000wcvu_101"
    camera_entity = get_camera_from_entity_id(hass, entity_id)

    image_url = f"{TEST_HOST}/ISAPI/Streaming/channels/101/picture"
    respx.get(image_url).respond(content=b"binary image data")
    image = await camera_entity.async_camera_image()
    assert image == b"binary image data"


@respx.mock
@pytest.mark.parametrize("init_integration", ["DS-7608NXI-I2"], indirect=True)
async def test_camera_snapshot_device_error(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test camera snapshot with 2 attempts."""

    entity_id = "camera.ds_7608nxi_i0_0p_s0000000000ccrrj00000000wcvu_101"
    camera_entity = get_camera_from_entity_id(hass, entity_id)

    image_url = f"{TEST_HOST}/ISAPI/Streaming/channels/101/picture"
    route = respx.get(image_url)
    error_response = load_fixture("ISAPI/Streaming.channels.x0y.picture", "deviceError")
    route.side_effect = [
        httpx.Response(200, content=error_response),
        httpx.Response(200, content=error_response),
        httpx.Response(200, content=b"binary image data"),
    ]
    image = await camera_entity.async_camera_image()
    assert image == b"binary image data"


@respx.mock
@pytest.mark.parametrize("init_integration", ["DS-7616NI-Q2"], indirect=True)
async def test_camera_snapshot_alternate_url(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test camera snapshot with alternate url."""

    entity_id = "camera.ds_7616ni_q2_00p0000000000ccrre00000000wcvu_101"
    camera_entity = get_camera_from_entity_id(hass, entity_id)

    error_response = load_fixture("ISAPI/Streaming.channels.x0y.picture", "badXmlContent")
    image_url = f"{TEST_HOST}/ISAPI/Streaming/channels/101/picture"
    respx.get(image_url).respond(content=error_response)
    image_url = f"{TEST_HOST}/ISAPI/ContentMgmt/StreamingProxy/channels/101/picture"
    respx.get(image_url).respond(content=b"binary image data")
    image = await camera_entity.async_camera_image()
    assert image == b"binary image data"


device_data = {
    "DS-7608NXI-I2": {
        "entity_id": "camera.ds_7608nxi_i0_0p_s0000000000ccrrj00000000wcvu_101",
        "codec": "H.264",
        "width": "3840",
        "height": "2160",
        "rtsp_port": 10554,
    },
    "DS-7616NI-Q2": {
        "entity_id": "camera.ds_7616ni_q2_00p0000000000ccrre00000000wcvu_101",
        "codec": "H.265",
        "width": "2560",
        "height": "1440",
        "rtsp_port": 554,
    },
}

@pytest.mark.parametrize("init_integration", ["DS-7608NXI-I2", "DS-7616NI-Q2"], indirect=True)
async def test_camera_stream_info(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test camera snapshot with alternate url."""

    data = device_data[init_integration.title]
    entity_id = data["entity_id"]
    camera_entity = get_camera_from_entity_id(hass, entity_id)

    assert camera_entity.stream_info.codec == data["codec"]
    assert camera_entity.stream_info.width == data["width"]
    assert camera_entity.stream_info.height == data["height"]

    stream_url = await camera_entity.stream_source()
    assert stream_url == f"rtsp://u1:%2A%2A%2A@1.0.0.255:{data['rtsp_port']}/Streaming/channels/101"

@pytest.mark.parametrize("init_integration", ["DS-2TD1228-2-QA"], indirect=True)
async def test_camera_multichannel(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    entry = init_integration

    device: HikvisionDevice = entry.runtime_data
    assert len(device.cameras) == 2 # video channel + thermal channel
    assert device.cameras[0].input_port == 1
    assert device.cameras[1].input_port == 2


@pytest.mark.parametrize("init_integration", ["DS-7608NXI-I2", "DS-7732NI-M4"], indirect=True)
async def test_nvr_with_onvif_cameras(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Test proxy cameras with repeated serial no."""

    entry = init_integration
    device: HikvisionDevice = entry.runtime_data

    unique_serial_no = set()
    for camera in device.cameras:
        unique_serial_no.add(camera.serial_no)

    assert len(device.cameras) == len(unique_serial_no)


@pytest.fixture
def nvr_channels(monkeypatch):
    """Provide changeable NVR channels and four H.265 streams."""
    data = json.loads(Path("tests/fixtures/devices/DS-7608NXI-I2.json").read_text())["data"]["ISAPI"]
    channels = deepcopy(data["ContentMgmt/InputProxy/channels"]["response"]["InputProxyChannelList"]["InputProxyChannel"])
    driveway, garden = channels[0], channels[2]
    driveway["sourceInputPortDescriptor"].update(
        proxyProtocol="HIKVISION", ipAddress="192.168.254.4", managePortNo="8000", srcInputPort="1"
    )
    garden["name"] = None
    garden["sourceInputPortDescriptor"].update(
        proxyProtocol="ONVIF", ipAddress="192.168.254.3", managePortNo="80", srcInputPort="1", serialNumber=None
    )
    selected = [garden]
    original_request = ISAPIClient.request
    original_refresh = Camera.async_refresh_providers

    async def refresh_providers(camera, *, write_state=True):
        await original_refresh(camera, write_state=write_state)
        await asyncio.sleep(0)

    async def request(client, method, url, present="dict", data=None):
        if method == "GET" and url == "ContentMgmt/InputProxy/channels":
            return {"InputProxyChannelList": {"InputProxyChannel": deepcopy(selected)}}
        if method == "GET" and url.startswith("Streaming/channels/"):
            stream_id = url.rsplit("/", 1)[-1]
            if stream_id in ("101", "102", "301", "302"):
                response = deepcopy(streams[stream_id])
                response["StreamingChannel"]["Video"]["videoCodecType"] = "H.265"
                if stream_id.startswith("3"):
                    response["StreamingChannel"]["Audio"].update(enabled="true", audioCompressionType="UNKOWN")
                return response
            return {}
        return await original_request(client, method, url, present, data)

    streams = {stream: data[f"Streaming/channels/{stream}"]["response"] for stream in ("101", "102", "301", "302")}
    monkeypatch.setattr(ISAPIClient, "request", request)
    monkeypatch.setattr(Camera, "async_refresh_providers", refresh_providers)
    return selected, driveway, garden


def assert_nvr_camera_registry(hass, entry, channels):
    """Assert all streams are registered against their camera and NVR."""
    device = entry.runtime_data
    registry = er.async_get(hass)
    devices = dr.async_get(hass)
    nvr = devices.async_get_device_by_identifier(("hikvision_next", device.device_info.serial_no), entry.entry_id)
    assert nvr is not None
    assert [camera.id for camera in device.cameras] == [int(channel["id"]) for channel in channels]
    result = {}
    for channel in channels:
        camera_id = int(channel["id"])
        camera = device.get_camera_by_id(camera_id)
        assert camera.input_port == 1
        source = channel["sourceInputPortDescriptor"]
        expected_serial = source["serialNumber"] or f"{device.device_info.serial_no}_{source['proxyProtocol']}_{camera_id}"
        assert camera.serial_no == expected_serial
        camera_device = devices.async_get_device_by_identifier(("hikvision_next", camera.serial_no), entry.entry_id)
        assert camera_device is not None
        assert camera_device.id != nvr.id
        assert camera_device.via_device_id == nvr.id
        for suffix in (1, 2):
            stream_id = camera_id * 100 + suffix
            unique_id = slugify(f"{device.device_info.serial_no.lower()}_{stream_id}")
            entity_id = registry.async_get_entity_id("camera", "hikvision_next", unique_id)
            assert entity_id is not None
            registered = registry.async_get(entity_id)
            assert registered.device_id == camera_device.id
            assert registered.disabled == (suffix == 2)
            if suffix == 1:
                assert hass.states.get(entity_id) is not None
            result[stream_id] = (entity_id, registered.device_id)
    return result


@pytest.mark.parametrize("channel_ids", [(3,), (1, 3), (3, 1)])
async def test_nvr_camera_registry(hass, mock_isapi, mock_config_entry, nvr_channels, channel_ids):
    """Register D3 alone or both channels in either order."""
    selected, driveway, garden = nvr_channels
    selected[:] = [driveway if channel_id == 1 else garden for channel_id in channel_ids]
    mock_device_endpoints("DS-7608NXI-I2")
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    assert mock_config_entry.state == ConfigEntryState.LOADED
    assert_nvr_camera_registry(hass, mock_config_entry, selected)


async def test_nvr_camera_registry_after_reconfigure(hass, mock_isapi, mock_config_entry, nvr_channels):
    """Adding D1 and reconfiguring preserves D3 identifiers and device assignments."""
    selected, driveway, garden = nvr_channels
    mock_device_endpoints("DS-7608NXI-I2")
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    before = assert_nvr_camera_registry(hass, mock_config_entry, selected)
    hass.config_entries.async_update_entry(mock_config_entry, unique_id=mock_config_entry.runtime_data.device_info.serial_no)

    selected.insert(0, driveway)
    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(result["flow_id"], user_input=TEST_CONFIG)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    await hass.async_block_till_done()
    assert mock_config_entry.state == ConfigEntryState.LOADED
    after = assert_nvr_camera_registry(hass, mock_config_entry, selected)
    assert {stream: after[stream] for stream in before} == before
